#!/usr/bin/env bash
# Backup das sessões, memórias e configuração do Claude Code e do Codex num segundo disco.
#
#   DESTINO=/mnt/outro-disco/sessoes tools/backup-sessoes.sh              # faz o backup
#   DESTINO=/mnt/outro-disco/sessoes tools/backup-sessoes.sh restaurar ~/volta   # copia o espelho para ~/volta
#
# DESTINO pode ficar em ~/.config/backup-sessoes.conf (arquivo bash), junto com:
#   EXTRAS=(notas/FALHAS.md)   # arquivos a mais no pacote diário, relativos ao $HOME
#   AVISO_CMD=meu-aviso        # comando chamado com a mensagem quando algo falha
#   DIAS=35                    # quantos dias guardar os pacotes (o do dia 01 fica sempre)
#   MONTAGEM=/mnt/outro-disco  # exige este disco montado
#   PERMITE_MESMO_DISCO=1      # aceita DESTINO no mesmo disco do $HOME
# DESTINO da variável de ambiente vence o do arquivo. Lê só ~/.claude e ~/.codex.
#   versoes/AAAA-MM-DD/ cópia anterior de arquivo que encolheu na origem
#
#   espelho/            sessões e memórias: acrescenta e atualiza, nunca apaga
#   fotos/AAAA-MM-DD/   configuração, regras, skills, memórias (tar.gz) e bancos SQLite
# Arquivos de credenciais ficam de fora, mas conversas podem conter chaves coladas: a pasta fica 700.
set -u
umask 077
CONF=${BACKUP_SESSOES_CONF:-$HOME/.config/backup-sessoes.conf}
D_ENV=${DESTINO:-}
MODO=${1:-}
ALVO=${2:-}
[ -z "$ALVO" ] || ALVO=$(realpath -m "$ALVO")
cd "$HOME" || exit 1
EXTRAS=()
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"
DESTINO=${D_ENV:-${DESTINO:-}}
DIAS=${DIAS:-35}
aborta() { echo "$1"; [ -n "${AVISO_CMD:-}" ] && $AVISO_CMD "Backup das sessões não rodou: $1"; exit "${2:-1}"; }
[ -n "$DESTINO" ] || aborta "Defina DESTINO (variável ou $CONF)" 2
[ -z "${MONTAGEM:-}" ] || mountpoint -q "$MONTAGEM" || aborta "$MONTAGEM não está montado"

if [ "$MODO" = restaurar ]; then
  [ -n "$ALVO" ] || aborta "uso: backup-sessoes.sh restaurar <pasta>" 2
  FOTO=$(ls -d "$DESTINO"/fotos/*/ 2>/dev/null | sort | tail -1)
  [ -f "${FOTO}config.tar.gz" ] || aborta "sem pacote de configuração em $DESTINO/fotos"
  mkdir -p "$ALVO/.claude" "$ALVO/.codex" "$ALVO/.local/share/execucao-longa/arquivo" || exit 1
  for P in claude:.claude codex:.codex arquivo:.local/share/execucao-longa/arquivo; do
    [ -d "$DESTINO/espelho/${P%:*}" ] || continue
    rsync -a --ignore-existing "$DESTINO/espelho/${P%:*}/" "$ALVO/${P#*:}/" || exit 1
  done
  tar -xzf "${FOTO}config.tar.gz" -C "$ALVO" --skip-old-files || exit 1
  for B in "$FOTO"*.sqlite; do
    [ ! -f "$B" ] || [ -e "$ALVO/.codex/$(basename "$B")" ] || cp "$B" "$ALVO/.codex/" || exit 1
  done
  echo "Restaurado em $ALVO (arquivos que já existiam não foram tocados)"
  exit 0
fi

DIA=$(date +%F)
PAI=$DESTINO
while [ ! -e "$PAI" ]; do PAI=$(dirname "$PAI"); done
[ "${PERMITE_MESMO_DISCO:-0}" = 1 ] || [ "$(stat -c %d "$PAI")" != "$(stat -c %d "$HOME")" ] \
  || aborta "DESTINO está no mesmo disco do \$HOME (disco desmontado? PERMITE_MESMO_DISCO=1 aceita)"
mkdir -p "$DESTINO/espelho/claude" "$DESTINO/espelho/codex" "$DESTINO/espelho/arquivo" "$DESTINO/fotos/$DIA" \
  && chmod 700 "$DESTINO" || aborta "não consegui criar as pastas em $DESTINO"
FALHAS=0
falha() { echo "FALHA: $1"; FALHAS=$((FALHAS+1)); }
SEM_CHAVES=(--exclude=.env --exclude='.env.*' --exclude=.credentials.json --exclude=credentials.json --exclude=auth.json --exclude=token.json)
copia() {   # $1=destino, resto=origens (o caminho depois do "./" é preservado)
  local D=$1 O L=(); shift
  for O in "$@"; do [ -e "$O" ] && L+=("$O"); done
  [ ${#L[@]} -gt 0 ] || return 0
  # arquivo que encolheu na origem: guarda a cópia anterior antes de sobrescrever
  local S REL
  for O in "${L[@]}"; do
    REL=${O#*/./}; REL=${REL:-.}; S=${O%%/./*}
    local SALVOU=1 TAM F V
    [ -e "$D/$REL" ] || continue
    while read -r TAM F; do
      F=${F#./}
      if [ -f "$S/$F" ] && [ "$(stat -Lc %s "$S/$F")" -lt "$TAM" ]; then
        V="$DESTINO/versoes/$DIA/$(basename "$D")/$F"
        [ ! -e "$V" ] || V="$V.$(date +%H%M%S%N)"   # nunca reaproveita uma versão
        mkdir -p "$(dirname "$V")" && cp -p "$D/$F" "$V.tmp" && mv "$V.tmp" "$V" || { rm -f "$V.tmp"; SALVOU=0; }
      fi
    done < <(cd "$D" && find "$REL" -type f -printf '%s %p\n')
    # sem a versão anterior guardada, não sobrescreve
    [ $SALVOU = 1 ] || { falha "não guardei a versão anterior em $REL; nada sobrescrito"; return; }
  done
  rsync -aRL "${SEM_CHAVES[@]}" "${L[@]}" "$D/"
  local rc=$?
  [ $rc = 0 ] || [ $rc = 24 ] || falha "rsync $D (saída $rc)"   # 24 = arquivo sumiu durante a cópia
}
copia "$DESTINO/espelho/claude" .claude/./projects .claude/./history.jsonl .claude/./file-history .claude/./plans .claude/./todos .claude/./tasks
copia "$DESTINO/espelho/codex" .codex/./sessions .codex/./archived_sessions .codex/./history.jsonl .codex/./session_index.jsonl .codex/./memories
copia "$DESTINO/espelho/arquivo" .local/share/execucao-longa/arquivo/./   # sessões comprimidas pelo arquivar-sessoes.py

# bancos SQLite do Codex: cópia consistente
for B in "$HOME"/.codex/{memories_*,goals_*,thread_history_*,state_*}.sqlite; do
  [ -f "$B" ] || continue
  N=$(basename "$B")
  # o histórico de conversas é grande (GB): uma cópia só no espelho, não uma por dia
  case $N in thread_history_*) SAI="$DESTINO/espelho/codex/$N";; *) SAI="$DESTINO/fotos/$DIA/$N";; esac
  { rm -f "$SAI.tmp"; python3 - "$B" "$SAI.tmp" <<'PY' && mv "$SAI.tmp" "$SAI"; } || { rm -f "$SAI.tmp"; falha "sqlite $N"; }
import sqlite3, sys
o = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True); d = sqlite3.connect(sys.argv[2])
o.backup(d); d.close()
PY
done

L=()
for O in .claude/{CLAUDE.md,settings.json,settings.local.json,agents,hooks,runbooks,skills} .claude/projects/*/memory \
         .codex/{AGENTS.md,config.toml,hooks.json,rules,hooks,skills,memories} .agents/skills ${EXTRAS[@]+"${EXTRAS[@]}"}; do
  [ -e "$O" ] && L+=("$O")
done
if [ ${#L[@]} -gt 0 ]; then   # -h segue os links (skills que apontam para outras pastas)
  tar -czhf "$DESTINO/fotos/$DIA/config.tar.gz" --exclude=node_modules --exclude=.git --exclude=venv --exclude=.venv \
      "${SEM_CHAVES[@]}" "${L[@]}"
  rc=$?; [ $rc -le 1 ] || falha "tar da configuração (saída $rc)"
fi

[ -n "$(find "$DESTINO/espelho" -name '*.jsonl*' -print -quit)" ] || falha "nenhuma sessão copiada"
[ $FALHAS -gt 0 ] || find "$DESTINO/fotos" -mindepth 1 -maxdepth 1 -type d -mtime +"$DIAS" ! -name '*-01' -exec rm -rf {} +
echo "$(date '+%F %T'): $FALHAS falha(s)" | tee -a "$DESTINO/rotina.log"
if [ $FALHAS -gt 0 ]; then
  [ -n "${AVISO_CMD:-}" ] && $AVISO_CMD "Falha no backup das sessões ($DIA): $FALHAS erro(s)"
  exit 1
fi
