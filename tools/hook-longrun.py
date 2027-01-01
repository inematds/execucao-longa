#!/usr/bin/env python3
"""Hook do Claude Code para execuções longas, handoff conferido e sessão parada (cache vencido).

Em QUALQUER sessão (sem longrun ativo):
  PostToolUse / UserPromptSubmit → nas faixas 2 e 3 (70% e 85% do ponto de compactação): grave o handoff agora (skill session-handoff),
      enquanto o cache ainda está quente; na faixa 3 também sugira sessão nova. (1.14.11: o pedido por marco de tokens, 150 mil + 50 mil,
      fica desligado por padrão; LONGRUN_HANDOFF_TOKENS=150000 religa.)
  SessionStart (compact)        → houve compactação: releia o handoff recente desta sessão junto com o resumo (ou grave um, se não houver); na 3ª compactação da
      mesma sessão, peça também sessão nova (/clear + /prime).
  Conferência do handoff        → depois de cada pedido, o hook procura na transcrição uma gravação em
      handoffs/history/ feita depois do pedido e confere que o arquivo existe. Se em 8 eventos não houver,
      cobra de novo (até 2 vezes) e depois avisa o usuário que o handoff NÃO foi gravado. Ao achar, avisa
      "handoff conferido". Só vale em projeto com a pasta handoffs/.
  UserPromptSubmit após pausa   → se a última resposta foi há mais de 60 min (o cache venceu) e o contexto é
      grande, BLOQUEIA uma vez o envio e explica: reenviar continua (relendo tudo sem cache) ou /clear limpa.
      Desde a 1.7.1 o aviso traz /prime com o snapshot gravado por ESTA sessão (saída do handoff-grava.py na
      transcrição), não o mais novo do projeto, que pode ser de outra sessão.
      1.8.5: sem handoff desta sessão, o aviso diz que NÃO há handoff e pede para gravar antes do /clear.
      1.8.2: depois de um handoff por ociosidade, quem volta ANTES de 1 h (sem bloqueio) vê uma linha visível com
      a hora e /clear + /prime <arquivo>, uma vez por handoff.
  SessionStart (clear)          → aponta o último handoff do projeto para o agente ler com /prime se o pedido
      continuar aquele trabalho.
  Stop (handoff por ociosidade, 1.5.x) → ao fim de uma resposta, com contexto ≥ 200 mil tokens (piso da compactação
      por ociosidade) e a pasta handoffs/, só AGENDA (systemd-run --user, um timer por sessão, refeito a cada resposta)
      uma conferência para daqui a 45 min (1.9.6; era 30). Se a sessão continuar parada (transcrição sem mudança), sem handoff desta
      sessão gravado até 5 min antes da última resposta (1.8.6; antes eram 30 min e o fim do trabalho ficava de fora) e com o cache de 1 h ainda valendo (< 55 min), o próprio hook grava o handoff numa
      CÓPIA da sessão (claude -p --resume --fork-session, mesmo modelo → cache quente), que só pode rodar o
      handoff-grava.py e ler arquivos. Nada interrompe quem está trabalhando: o pedido "Handoff contínuo" da 1.1–1.4
      (block no Stop a cada 30 min de trabalho) fica desligado por padrão (LONGRUN_CONTINUO_TOKENS=200000 religa).
  Medição de retomada (1.6.x) → se o snapshot mais novo do projeto tem a seção "Perguntas-teste" (kit
      agente-claude-codex 1.5.2+), depois de compactar (modo compactada), de `--resume` (retomada) e no reenvio
      depois da pausa com cache vencido (continuada), o agente responde as 5 perguntas DE MEMÓRIA antes de abrir o
      handoff, e manda as respostas para tools/nota-retomada.py, que dá a nota pelas chaves (1.10.6); na sessão limpa, pede a nota do /prime (prime).
      `nota-retomada.py --relatorio` compara os modos. LONGRUN_MEDIR=0 desliga.

Com longrun/*/state.md sem "concluído" no projeto, valem as mensagens de execução longa abaixo
(que também incluem o handoff nas faixas 2 e 3):

  PreCompact                    → systemMessage: salve state/progress/canal antes do resumo
  SessionStart (compact|resume) → additionalContext: releia goal → state → plan → canal → fim de progress/failures
  PostToolUse / UserPromptSubmit → faixas de uso do contexto (padrão 50/70/85%), uma vez por faixa por sessão:
      faixa 1: registrar conhecimento no canal.md
      faixa 2: atualizar estado e pedir /compact
      faixa 3: handoff + seguir a tarefa em curso; sessão nova + /prime só quando ela terminar

A % é calculada sobre o ponto em que o Claude Code compacta por TAMANHO: ~967 mil nos modelos de 1M (doc
settings-reference; CLAUDE_CODE_AUTO_COMPACT_WINDOW ou LONGRUN_TETO mudam) → faixas em ~484/677/822 mil.
As 93 compactações do Opus 5.5 de 07 a 15/10/2026 entre 200 e 575 mil NÃO eram por tamanho: todas vieram
53–58 min depois da última resposta (compactação por OCIOSIDADE, antes do cache de 1 h vencer, só acima de
~200 mil). O 1.2.x usava teto de 225 mil por ter lido isso errado, e as faixas disparavam no meio do trabalho.
Depois de uma compactação a % cai e as faixas voltam a valer.

Ajustes por ambiente: LONGRUN_FAIXAS="50,70,85"  LONGRUN_TETO=<tokens>  LONGRUN_JANELA=<força a janela>
  LONGRUN_PAUSA_MIN=60  LONGRUN_PAUSA_TOKENS=150000 (0 desliga o bloqueio)  LONGRUN_DEBUG=<arquivo>
  LONGRUN_OCIOSO_MIN=45  LONGRUN_OCIOSO_TOKENS=LONGRUN_PAUSA_TOKENS (150000; 0 desliga; 1.13.9: igual ao bloqueio da pausa)  LONGRUN_CACHE_MIN=55
  LONGRUN_HANDOFF_TOKENS=0 (1.14.11: desligado; >0 religa o pedido da 1.14.9, ao passar daqui e de novo a cada LONGRUN_HANDOFF_PASSO=50000)
  LONGRUN_CONTINUO_TOKENS=0 (o pedido antigo no Stop; >0 religa)  LONGRUN_CONTINUO_MIN=30
  LONGRUN_AVISOS=0 desliga os avisos de fim, 1 força  LONGRUN_AVISOS_MODELO=original (1.15.13: formato anterior; sem ela, o de blocos)
  Testes: LONGRUN_AGENDAR_ARQ=<arquivo> registra o agendamento sem systemd; LONGRUN_CLAUDE_CMD troca o claude da cópia.
O Claude Code grava a transcrição com atraso: o aviso de faixa costuma chegar uma chamada de ferramenta depois.
"""
import datetime, json, os, pathlib, re, subprocess, sys, time

VERSAO = "1.15.14"

ESTADO = pathlib.Path(os.environ.get("LONGRUN_ESTADO", pathlib.Path.home() / ".local/state/execucao-longa/faixas"))
COBRAR_APOS = 8      # eventos sem handoff antes de cobrar de novo
MAX_COBRANCAS = 2


def env_int(nome, padrao):
    try:
        return int(os.environ.get(nome, padrao))
    except ValueError:
        return padrao


AVISOS_ARQ = pathlib.Path(__file__).resolve().parent.parent / "regras" / "avisos-terminal.md"
AVISOS = ""  # 1.13.7: preenchido no SessionStart de sessão interativa; saida() anexa ao additionalContext
REINICIO = ()  # 1.14.13: (contexto, aviso na tela) quando a máquina reiniciou depois da última resposta


def avisos_terminal():
    """Regras de aviso de fim (Terminei/Próximo/Sua resposta/pode fechar) só para sessão interativa.
    LONGRUN_AVISOS=1 força, 0 desliga; sem a variável, claude -p (entrypoint sdk*) e a cópia headless ficam sem."""
    v = os.environ.get("LONGRUN_AVISOS", "")
    if v == "0":
        return ""
    if v != "1" and (os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk") or os.environ.get("LONGRUN_HEADLESS")):
        return ""
    # 1.15.13 (Nei, 01/01/2027: "a pessoa pode escolher"): LONGRUN_AVISOS_MODELO=original usa regras/avisos-terminal-original.md
    modelo = os.environ.get("LONGRUN_AVISOS_MODELO", "").strip()
    nomes = [f"avisos-terminal-{modelo}.md"] if re.fullmatch(r"[\w-]+", modelo) else []
    for nome in nomes + [AVISOS_ARQ.name]:  # modelo que não existe cai no padrão
        try:
            return AVISOS_ARQ.with_name(nome).read_text().strip()
        except OSError:
            continue
    return ""


def reinicio(d):
    """1.14.13 (Nei, 30/12/2026): "se for dado anterior teria que colocar um novo dado quando subir e recuperar". A sessão volta
    mostrando "segue rodando, pode fechar" de antes da queda. Se a máquina ligou depois da última resposta, diz isso na tela
    e manda conferir tudo de novo. Para de avisar assim que houver uma resposta depois da partida."""
    if d.get("source") != "resume":
        return ()
    try:
        ligou = float(os.environ.get("LONGRUN_LIGOU") or re.search(r"^btime (\d+)", pathlib.Path("/proc/stat").read_text(), re.M)[1])
    except (OSError, TypeError, ValueError):
        return ()
    ultima = ultima_resposta(d.get("transcript_path", ""))
    if not ultima or ultima >= ligou:
        return ()
    def quando(e):
        return time.strftime("%H:%M" if time.time() - e < 64800 else "%d/%m %H:%M", time.localtime(e))
    return (f"O COMPUTADOR REINICIOU às {quando(ligou)}, depois da sua última resposta ({quando(ultima)}). O quadro que está na "
            "conversa é de ANTES da queda e pode estar errado: serviços de systemd-run, renders e sessões em curso morrem com a "
            "máquina. Na próxima resposta, antes de qualquer coisa, confira de verdade cada item que você disse que seguia "
            "sozinho, religue o que morreu (só o que esta sessão registrou) e dê um quadro novo, dizendo o que caiu, o que "
            "voltou e o que falta. Nunca repita o quadro antigo.",
            f"⚠️ O computador reiniciou às {quando(ligou)}. O que está escrito acima é das {quando(ultima)}, de antes da queda, e "
            "pode não valer mais. Escreva \"como está\" que eu confiro tudo e dou o quadro novo.")


def saida(obj):
    global AVISOS, REINICIO
    h = obj.get("hookSpecificOutput")
    if REINICIO:
        if not h:
            h = obj["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": ""}
        h["additionalContext"] = "\n\n".join(x for x in (REINICIO[0], h.get("additionalContext", "")) if x)
        obj["systemMessage"] = "\n".join(x for x in (REINICIO[1], obj.get("systemMessage", "")) if x)
        REINICIO = ()
    if AVISOS and h and h.get("hookEventName") == "SessionStart":
        h["additionalContext"] = "\n\n".join(x for x in (h.get("additionalContext", ""), AVISOS) if x)
        AVISOS = ""
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(0)


def raiz_de(cwd):
    try:
        return subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, timeout=5).stdout.strip() or cwd
    except Exception:
        return cwd


def ativas(raiz):
    out = []
    for s in sorted(pathlib.Path(raiz).glob("longrun/*/state.md")):
        t = s.read_text(errors="ignore").lower()
        if "concluído" not in t and "concluido" not in t:
            out.append(str(s.parent.relative_to(raiz)))
    return out


# ---------- estado por sessão ----------
def arq_estado(d):
    return ESTADO / re.sub(r"[^A-Za-z0-9_-]", "_", d.get("session_id", "sem-id"))


def carregar(d):
    try:
        t = arq_estado(d).read_text().strip()
    except OSError:
        return {}
    try:
        v = json.loads(t)
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {"nivel": int(v)}  # formato antigo: só o número da faixa


def salvar(d, st):
    ESTADO.mkdir(parents=True, exist_ok=True)
    arq_estado(d).write_text(json.dumps(st))


# ---------- leitura da transcrição ----------
def fim_transcricao(transcript, tamanho=2 << 20):
    try:
        tam = os.path.getsize(transcript)
        with open(transcript, "rb") as f:
            f.seek(max(0, tam - tamanho))
            return f.read().splitlines(), tam <= tamanho
    except (OSError, TypeError):
        return [], True


def janela_settings(modelo=""):
    """autoCompactWindow das settings do usuário (1.11.7): modelSettings.<modelo>.autoCompactWindow vence o topo
    (como no /autocompact). Aceita número ou '400k'/'1M'; 'auto' ou ausente → 0."""
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    try:
        d = json.load(open(os.path.join(base, "settings.json")))
    except (OSError, ValueError):
        return 0
    v = None
    for nome, cfg in (d.get("modelSettings") or {}).items():
        if modelo and isinstance(cfg, dict) and nome.lower() in modelo and "autoCompactWindow" in cfg:
            v = cfg["autoCompactWindow"]
    if v is None:
        v = d.get("autoCompactWindow")
    s = str(v or "").strip().lower()
    mult = 1_000 if s.endswith("k") else 1_000_000 if s.endswith("m") else 1
    try:
        return int(float(s.rstrip("km")) * mult)
    except ValueError:
        return 0


def ponto_compactacao(janela, modelo=""):
    """Onde o Claude Code compacta por TAMANHO: LONGRUN_TETO, senão CLAUDE_CODE_AUTO_COMPACT_WINDOW (documentado,
    100 mil..janela), senão autoCompactWindow das settings, senão ~96,7% da janela (doc: "about 967K tokens on
    native 1M models")."""
    teto = (env_int("LONGRUN_TETO", 0) or env_int("CLAUDE_CODE_AUTO_COMPACT_WINDOW", 0)
            or janela_settings(modelo))
    if teto:
        return max(100_000, min(teto, janela))
    return janela * 967 // 1000


def tokens_pos_compactacao(ln):
    """postTokens se a linha for mesmo o registro de compactação; None se só cita o termo (texto, saída de ferramenta)."""
    try:
        d = json.loads(ln)
        if d.get("type") != "system" or d.get("subtype") != "compact_boundary":
            return None
        return int((d.get("compactMetadata") or {}).get("postTokens") or 0)
    except (ValueError, AttributeError, TypeError):
        return None


def uso_contexto(transcript):
    """(tokens, janela efetiva) do último usage da transcrição; lê só o fim do arquivo.
    1.14.12 (25/12/2026): usage anterior à última compactação não vale. Até sair a 1ª resposta depois dela, os
    tokens são o postTokens do compact_boundary (0 se não vier); o usage velho só diz o modelo."""
    for janela_leitura in (2 << 20, 32 << 20):
        linhas, inteiro = fim_transcricao(transcript, janela_leitura)
        pos = None
        for ln in reversed(linhas):
            if pos is None and b'"compact_boundary"' in ln:
                pos = tokens_pos_compactacao(ln)
            if b'"usage"' not in ln:
                continue
            try:
                m = json.loads(ln).get("message") or {}
                u = m["usage"]
            except (ValueError, KeyError, AttributeError, TypeError):
                continue
            tok = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
            modelo = (m.get("model") or "").lower()
            if pos is not None:
                tok = pos
            janela = env_int("LONGRUN_JANELA", 0) or (200_000 if "haiku" in modelo and tok <= 200_000 else 1_000_000)
            return tok, ponto_compactacao(janela, modelo)
        if inteiro:
            break
    return 0, 0


def ts_iso(s):
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return 0.0


COMANDO_LOCAL = ("<local-command-caveat>", "<local-command-stdout>", "<command-name>")


def ultima_atividade(transcript):
    """Hora (epoch) da última linha de TRABALHO (user/assistant) na transcrição; 0.0 se não houver.
    Não usa a data do arquivo: o Claude Code acrescenta linhas sem carimbo (api-request-blob, cost-state)
    depois da resposta (1.8.5). Também ignora linhas COM carimbo que não são trabalho: system/away_summary
    (gravado 3–12 min depois da resposta quando o usuário troca de foco) e comandos locais como /exit (1.8.6)."""
    linhas, _ = fim_transcricao(transcript)
    for ln in reversed(linhas):
        if b'"timestamp"' not in ln:
            continue
        try:
            reg = json.loads(ln)
        except ValueError:
            continue
        if reg.get("type") not in ("user", "assistant"):
            continue
        conteudo = (reg.get("message") or {}).get("content")
        if isinstance(conteudo, str) and any(m in conteudo for m in COMANDO_LOCAL):
            continue
        t = ts_iso(reg.get("timestamp", ""))
        if t:
            return t
    return 0.0


def ultima_resposta(transcript):
    """Hora (epoch) da última mensagem do assistente na transcrição."""
    linhas, _ = fim_transcricao(transcript)
    for ln in reversed(linhas):
        if b'"assistant"' not in ln:
            continue
        try:
            reg = json.loads(ln)
        except ValueError:
            continue
        if reg.get("type") == "assistant":
            return ts_iso(reg.get("timestamp", ""))
    return 0.0


RE_HIST = re.compile(r"handoffs/history/[A-Za-z0-9_.:+-]+\.md")


def handoff_gravado(transcript, desde, raiz):
    """Caminho do handoff gravado por ESTA sessão depois de `desde`, conferido no disco; None se não houver."""
    linhas, _ = fim_transcricao(transcript, 8 << 20)
    for ln in reversed(linhas):
        if (b"handoffs/history/" not in ln and b"handoff-grava" not in ln) or b'"tool_use"' not in ln:
            continue
        try:
            reg = json.loads(ln)
        except ValueError:
            continue
        if ts_iso(reg.get("timestamp", "")) < desde - 5:
            break
        for c in (reg.get("message") or {}).get("content") or []:
            if not isinstance(c, dict) or c.get("type") != "tool_use":
                continue
            entrada = json.dumps(c.get("input", {}), ensure_ascii=False)
            if "handoff-grava" in entrada:  # o script escolhe o nome: vale o snapshot mais novo gravado depois
                p = ultimo_handoff(raiz)
                if p and p.stat().st_size >= 200 and p.stat().st_mtime >= desde - 5:
                    return str(p.relative_to(raiz))
            for rel in RE_HIST.findall(entrada):
                p = pathlib.Path(raiz) / rel
                try:
                    if p.stat().st_size >= 200 and p.stat().st_mtime >= desde - 5:
                        return rel
                except OSError:
                    continue
    return None


def hora(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


# ---------- regras ----------
HANDOFF = ("grave o handoff AGORA com a skill session-handoff (script handoff-grava.py, mesmo --assunto do índice), "
           "sem esperar o usuário pedir: o cache ainda está quente e ler o histórico sai barato. Depois avise em uma linha "
           "que gravou e continue o trabalho.")
SEGUIR = (" Depois avise em uma linha e CONTINUE a tarefa que o usuário pediu até o fim: o handoff não encerra a sessão, "
          "não pare no meio nem peça /clear agora. Só quando a tarefa terminar, sugira sessão nova + /prime.")
HANDOFF_POS_COMPACT = ("O resumo da compactação guarda bem arquivos e passos recentes, mas não separa o confirmado do não "
                       "verificado nem as decisões do usuário: se esta sessão gravou um handoff (handoffs/history/), releia-o "
                       "agora junto com o resumo antes de agir. Se não gravou nenhum nos últimos 30 min, grave um com a skill "
                       "session-handoff e avise em uma linha. Depois continue a tarefa em curso.")


PERGUNTAS = ("Qual é a tarefa atual e o critério de pronto?", "Qual foi a última decisão e por quê?",
             "O que não pode mudar (restrição do usuário ou trava)?", "O que está pela metade?",
             "Qual é a próxima ação, por quê, e ela precisa de aprovação?")
NOTA = pathlib.Path(__file__).resolve().parent / "nota-retomada.py"
SECOES = ("## Perguntas-teste", "## Test questions")


def snapshot_com_perguntas(raiz, olhar=20):
    """Caminho relativo do snapshot mais novo (mtime) que tem a seção Perguntas-teste; None se não houver."""
    if os.environ.get("LONGRUN_MEDIR", "1") == "0":
        return None
    hist = pathlib.Path(raiz) / "handoffs" / "history"
    try:
        arqs = sorted(hist.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:olhar]
    except OSError:
        return None
    for p in arqs:
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if any(s in txt for s in SECOES):
            return str(p.relative_to(raiz))
    return None


def pedido_medir(d, raiz, modo, tok=0):
    """Texto que pede as 5 respostas de memória ANTES de abrir o handoff, e o registro da nota.
    Só contra o handoff gravado por ESTA sessão (1.7.2): o mais novo do projeto pode ser de outra sessão, e medir
    a memória desta contra ele dá nota falsa."""
    if os.environ.get("LONGRUN_MEDIR", "1") == "0":
        return ""
    rel = meu_handoff(d.get("transcript_path", ""), raiz)
    try:
        txt = (pathlib.Path(raiz) / rel).read_text(encoding="utf-8", errors="ignore") if rel else ""
    except OSError:
        txt = ""
    if not any(s in txt for s in SECOES):
        return ""
    perg = " ".join(f"{i}) {q}" for i, q in enumerate(PERGUNTAS, 1))
    cmd = (f"python3 {NOTA} --modo {modo} --respostas - --snapshot {rel} --raiz {raiz} "
           f"--sessao {d.get('session_id', '')}" + (f" --tokens {tok}" if tok else "")
           + " <<'FIM' (linhas '1. ...' a '5. ...') FIM")
    return (f"MEDIÇÃO DE RETOMADA (modo {modo}): ANTES de abrir qualquer arquivo ou reler o handoff, responda de memória, "
            f"uma linha cada, só com o que está no seu contexto agora ('não sei' vale): {perg} "
            "Mande as 5 respostas direto para o script, que dá a nota pelas chaves do handoff (você não corrige): "
            + cmd + " . Repita em uma linha a 'Nota da retomada' que o script imprimir e só então siga. ")


def janela_nativa(sid):
    """Ponto de compactação que o próprio Claude Code informa (1.14.10). Desde a 2.1.336 o
    context_window.used_percentage da statusLine é medido contra a auto-compactação; a barra grava
    ctx_pct e ctx_tokens no retrato da sessão (terminais/estado/<sid>.json). Base = tokens*100/pct.
    Retrato com mais de 15 min ou pct < 5 (arredondamento grosso) → 0, e vale a conta das settings."""
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", sid or ""):
        return 0
    pasta = os.environ.get("TERMINAIS_DIR") or os.path.expanduser("~/.local/share/inema/terminais")
    try:
        r = json.load(open(os.path.join(pasta, "estado", sid + ".json")))
        pct, tok, em = r.get("ctx_pct"), r.get("ctx_tokens"), r.get("em", 0)
        if time.time() - float(em) > 900 or not isinstance(pct, (int, float)) or pct < 5 or not tok:
            return 0
        return int(int(tok) * 100 / pct)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def subiu_faixa(d, st):
    """(nível novo, %, tokens, janela) quando o contexto entra numa faixa acima da última avisada; nível 0 se não."""
    tok, janela = uso_contexto(d.get("transcript_path", ""))
    if janela and not env_int("LONGRUN_TETO", 0):
        janela = janela_nativa(d.get("session_id", "")) or janela
    if not janela:
        return 0, 0, 0, 0
    pct = 100 * tok / janela
    faixas = [int(x) for x in os.environ.get("LONGRUN_FAIXAS", "50,70,85").split(",")]
    nivel = max([i + 1 for i, f in enumerate(faixas) if pct >= f], default=0)
    ultimo = st.get("nivel", 0)
    st["nivel"] = nivel  # cai depois de compactar → faixas voltam a valer
    return (nivel if nivel > ultimo else 0), pct, tok, janela


def passou_handoff(st, tok):
    """1.14.9 (Nei, 07/12/2026: "tem que salvar o handoff sempre que passar de 150 mil"): True quando o contexto
    cruza LONGRUN_HANDOFF_TOKENS (150 mil) ou mais um LONGRUN_HANDOFF_PASSO (50 mil) acima dele. Antes o handoff só
    era pedido na faixa 2 (~280 mil com a janela de 400 mil), e uma sessão parada entre 150 e 280 mil ficava sem ele.
    Devolve o marco cruzado (tokens) ou 0.
    1.14.11 (Nei, 15/12/2026: "corrige para pedir só em 70%"): desligado por padrão. Numa conversa a 22% do ponto de
    compactação o marco pediu handoff três vezes (150, 200 e 250 mil). O pedido fica só nas faixas 2 e 3; a sessão
    parada entre 150 mil e a faixa 2 segue coberta pelo handoff por ociosidade (LONGRUN_OCIOSO_TOKENS)."""
    piso = env_int("LONGRUN_HANDOFF_TOKENS", 0)
    if not piso or tok < piso:
        st["marco_handoff"] = 0  # cai depois de compactar → volta a valer
        return 0
    passo = env_int("LONGRUN_HANDOFF_PASSO", 50_000) or 10 ** 12
    marco = piso + (tok - piso) // passo * passo
    ultimo = st.get("marco_handoff", 0)
    st["marco_handoff"] = marco
    return marco if marco > ultimo else 0


def pedir_handoff(st, raiz):
    if (pathlib.Path(raiz) / "handoffs").is_dir():
        st.update(pedido=time.time(), eventos=0, cobrancas=0)


def conferir_handoff(d, st, raiz):
    """(additionalContext, systemMessage) da conferência de um handoff pedido antes."""
    if not st.get("pedido"):
        return None, None
    rel = handoff_gravado(d.get("transcript_path", ""), st["pedido"], raiz)
    if rel:
        st.pop("pedido", None)
        return None, f"Handoff conferido: {rel}."
    st["eventos"] = st.get("eventos", 0) + 1
    if st["eventos"] < COBRAR_APOS:
        return None, None
    st["eventos"] = 0
    if st.get("cobrancas", 0) >= MAX_COBRANCAS:
        st.pop("pedido", None)
        return None, f"Atenção: o handoff pedido às {hora(st.get('pedido_h', time.time()))} NÃO foi gravado; peça /session-handoff antes de limpar."
    st["cobrancas"] = st.get("cobrancas", 0) + 1
    st["pedido_h"] = st.get("pedido_h", st["pedido"])
    return ("O handoff pedido pelo hook às " + hora(st["pedido"]) + " AINDA NÃO FOI GRAVADO (nenhuma escrita nova em "
            "handoffs/history/ nesta sessão). Assim que terminar a ação em curso, grave-o com a skill session-handoff "
            "e avise em uma linha."), None


def pausa(d, st):
    """Bloqueia UMA vez o primeiro envio depois de uma pausa maior que o cache, se o contexto for grande."""
    if d.get("hook_event_name") != "UserPromptSubmit":
        return None
    # 1.10.7: aviso automático (fim de tarefa em segundo plano) e sessão headless (claude -p) não têm
    # humano para reenviar — bloquear mata a sessão (continua ia-no-bolso, 13/11/2026, ficou sem publicar).
    if str(d.get("prompt", "")).lstrip().startswith("<task-notification>"):
        return None
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return None
    minimo = env_int("LONGRUN_PAUSA_TOKENS", 150_000)
    if not minimo:
        return None
    t = d.get("transcript_path", "")
    ultima = ultima_resposta(t)
    parado = (time.time() - ultima) / 60 if ultima else 0
    if parado < env_int("LONGRUN_PAUSA_MIN", 60) or st.get("pausa_liberada") == ultima:
        return None
    tok, _ = uso_contexto(t)
    if tok < minimo:
        return None
    st["pausa_liberada"] = ultima  # reenviar passa
    h, m = divmod(int(parado), 60)
    auto = st.get("handoff_ocioso") or {}
    recente = auto.get("t", 0) >= ultima - 5
    if recente:
        st["ocioso_avisado"] = auto["t"]  # o bloqueio já cita o handoff: a linha de aviso_ocioso não repete
    feito = f" O handoff foi gravado sozinho às {hora(auto['t'])} ({auto.get('arquivo', '')})." if recente else ""
    meu = (auto.get("arquivo") if recente else None) or meu_handoff(t, raiz_de(d.get("cwd", "")))
    velho = auto.get("arquivo") if auto.get("t") and not recente else None
    if meu:
        prime = f"(handoff desta sessão; outra sessão pode ter gravado um mais novo)\n/clear\n/prime {meu}"
    elif velho:
        prime = (f"o handoff automático das {hora(auto['t'])} ({velho}) é ANTERIOR ao último trabalho: antes do /clear, "
                 "peça para atualizar (skill session-handoff), senão o fim do trabalho se perde.")
    else:
        prime = ("NENHUM handoff desta sessão foi gravado: antes do /clear, peça para gravar "
                 "(skill session-handoff), senão o /prime não terá o caminho deste trabalho.")
    return (f"Sessão parada há {h}h{m:02d}: o cache venceu e esta mensagem vai reprocessar ~{tok // 1000} mil tokens "
            f"do seu limite.{feito} Para continuar aqui, reenvie a mensagem. Para começar limpo: {prime}")


RE_SNAP = re.compile(rb"snapshot: (handoffs/history/[A-Za-z0-9_.:+-]+\.md)")


def meu_handoff(transcript, raiz):
    """Último snapshot gravado por ESTA sessão (linha 'snapshot: …' do handoff-grava.py na transcrição) que ainda
    existe no disco; None se não houver. Não usa o mais novo do projeto: outra sessão pode ter gravado depois."""
    if not raiz:
        return None
    linhas, _ = fim_transcricao(transcript, 8 << 20)
    for ln in reversed(linhas):
        if b"snapshot: handoffs/history/" not in ln or b'"tool_result"' not in ln:
            continue
        for m in reversed(RE_SNAP.findall(ln)):
            rel = m.decode()
            if (pathlib.Path(raiz) / rel).is_file():
                return rel
    return None


def ultimo_handoff(raiz):
    hist = pathlib.Path(raiz) / "handoffs" / "history"
    try:
        arqs = sorted(hist.glob("*.md"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return None
    return arqs[-1] if arqs else None


RE_INDICE = re.compile(r"^- `([a-z0-9-]+)` · (handoffs/history/[^ ]+\.md) · (.+)$")
RE_CARIMBO = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{6}Z)")


def indice_abertos(raiz):
    """[(slug, caminho, quando)] do índice do latest.md (handoff-grava.py); [] se não houver índice."""
    h = pathlib.Path(raiz) / "handoffs"
    try:
        txt = (h / "latest.md").read_text(encoding="utf-8")
    except OSError:
        txt = ""
    if "<!-- handoff-indice:inicio -->" in txt:
        bloco = txt.split("<!-- handoff-indice:inicio -->", 1)[1].split("<!-- handoff-indice:fim -->", 1)[0]
    else:  # latest.md sobrescrito por sessão com a skill antiga: o índice fica no indice.txt
        try:
            bloco = (h / "indice.txt").read_text(encoding="utf-8")
        except OSError:
            return []
    return [m.groups() for m in (RE_INDICE.match(ln.strip()) for ln in bloco.splitlines()) if m]


def carimbos_falsos(raiz, folga=600):
    """Snapshots cujo nome diz uma hora POSTERIOR à gravação (carimbo inventado). Nome anterior é normal
    (clone/checkout renova o mtime)."""
    ruins = []
    for p in (pathlib.Path(raiz) / "handoffs" / "history").glob("*.md"):
        m = RE_CARIMBO.match(p.name)
        if not m:
            continue
        try:
            nome = datetime.datetime.strptime(m[1], "%Y-%m-%dT%H%M%SZ").replace(
                tzinfo=datetime.timezone.utc).timestamp()
            if nome > p.stat().st_mtime + folga:
                ruins.append(p.name)
        except (ValueError, OSError):
            continue
    return sorted(ruins)


def ao_limpar(d, raiz):
    abertos = indice_abertos(raiz)
    falsos = carimbos_falsos(raiz)
    aviso = (f" Atenção: carimbo no nome posterior à gravação (inventado) em {', '.join(falsos)}; "
             "não confie na ordem pelo nome.") if falsos else ""
    if abertos:
        lista = "; ".join(f"{s} → {c} ({q})" for s, c, q in abertos)
        texto = (f"Sessão limpa. Trabalhos abertos neste projeto (índice do handoffs/latest.md): {lista}. "
                 "Outras sessões podem estar trabalhando no mesmo projeto. Se o primeiro pedido do usuário continuar "
                 "um deles, leia-o com a skill prime antes de agir; não retome publicação, envio ou deploy por "
                 "conta própria." + aviso)
    else:
        p = ultimo_handoff(raiz)
        if not p:
            return
        texto = (f"Sessão limpa. Último handoff deste projeto: {p.relative_to(raiz)} (gravado em "
                 f"{time.strftime('%d/%m %H:%M', time.localtime(p.stat().st_mtime))}; outras sessões podem gravar "
                 "no mesmo projeto). Se o primeiro pedido do usuário continuar aquele trabalho, leia-o com a skill "
                 "prime antes de agir; não retome publicação, envio ou deploy por conta própria." + aviso)
    rel = snapshot_com_perguntas(raiz)
    if rel:
        texto += (f" Se rodar o prime sobre um handoff com Perguntas-teste (o mais novo é {rel}), registre a nota do passo "
                  f"6c mandando as 5 respostas (tiradas dos arquivos de fonte, antes de comparar com o handoff) para o script, "
                  f"que dá a nota: python3 {NOTA} --modo prime --respostas - --snapshot <snapshot lido> --raiz {raiz} "
                  f"--sessao {d.get('session_id', '')}")
    saida({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": texto}})


def continuo(d, st, raiz):
    """Stop: pede UMA atualização do handoff com o cache quente; None se não for hora."""
    minimo = env_int("LONGRUN_CONTINUO_TOKENS", 0)
    if not minimo or d.get("stop_hook_active") or not (pathlib.Path(raiz) / "handoffs").is_dir():
        return None
    intervalo = env_int("LONGRUN_CONTINUO_MIN", 30) * 60
    agora = time.time()
    if agora - st.get("continuo", 0) < intervalo:
        return None
    t = d.get("transcript_path", "")
    tok, _ = uso_contexto(t)
    if tok < minimo or handoff_gravado(t, agora - intervalo, raiz):
        return None
    st["continuo"] = agora
    pedir_handoff(st, raiz)  # a conferência confirma nos próximos eventos
    return (f"Handoff contínuo: contexto em {tok // 1000} mil tokens e nenhum handoff desta sessão nos últimos "
            f"{intervalo // 60} min. Atualize o handoff com a skill session-handoff "
            "(script handoff-grava.py, mesmo --assunto do índice do latest.md): com o cache quente sai barato. "
            "Se você só parou para esperar algo ou terminou a tarefa, termine com uma linha \"Handoff atualizado: <arquivo>\". "
            "Se parou no meio de uma tarefa pedida pelo usuário que ainda dá para continuar, grave e continue nela.")


# ---------- handoff por ociosidade ----------
DIR_LOG = pathlib.Path.home() / ".local/state/execucao-longa"
GRAVA = pathlib.Path.home() / ".claude/skills/session-handoff/scripts/handoff-grava.py"
CENTRAL = pathlib.Path(os.environ.get("LONGRUN_HANDOFF_CENTRAL", str(pathlib.Path.home() / "projetos/wifi")))


def raiz_handoff(raiz):
    """Onde o handoff por ociosidade é gravado (1.12.7): na pasta handoffs/ do projeto da sessão; se ela não existir,
    no hub central (~/projetos/wifi/handoffs, LONGRUN_HANDOFF_CENTRAL). Antes, projeto sem handoffs/ ficava sem
    handoff nenhum: em 28/11/2026 uma sessão aberta no youtube-bombando (sem handoffs/), trabalhando no
    rede-inema-pro, parou com 267 mil de contexto e o cache venceu sem handoff. None = nenhum lugar."""
    if (pathlib.Path(raiz) / "handoffs").is_dir():
        return str(raiz)
    return str(CENTRAL) if (CENTRAL / "handoffs").is_dir() else None


def log_ocioso(msg):
    try:
        DIR_LOG.mkdir(parents=True, exist_ok=True)
        with open(DIR_LOG / "ocioso.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


COBERTURA_MIN = 5  # handoff gravado até 5 min antes da última resposta conta como "recente"


def decidir_ocioso(agora, ultimo_stop, atividade, tok, minimo, ja_tem_handoff, cache_min=55, folga=60):
    """(gravar?, motivo). Pura: o agendamento acorda 45 min depois do último Stop e decide."""
    if atividade > ultimo_stop + folga:
        return False, "a sessão andou depois da última resposta"
    if agora - ultimo_stop > cache_min * 60:
        return False, "o cache já venceu"
    if tok < minimo:
        return False, "contexto pequeno"
    if ja_tem_handoff:
        return False, "já há handoff recente desta sessão"
    return True, "parada, sem handoff recente e com cache quente"


def unidade_de(sid):
    return "longrun-ocioso-" + re.sub(r"[^A-Za-z0-9]", "", sid)[:12]


def agendar(unidade, minutos, cmd):
    arq = os.environ.get("LONGRUN_AGENDAR_ARQ")
    if arq:  # testes
        with open(arq, "a") as f:
            f.write(json.dumps({"unidade": unidade, "minutos": minutos, "cmd": cmd}) + "\n")
        return
    subprocess.run(["systemctl", "--user", "stop", f"{unidade}.timer", f"{unidade}.service"],
                   capture_output=True, timeout=10)
    env = [f"--setenv={k}={os.environ[k]}" for k in ("PATH", "HOME", "LONGRUN_ESTADO") if os.environ.get(k)]
    # Hora fixa (--on-calendar), não contagem (--on-active): cada daemon-reload zera a contagem, e numa máquina que
    # recarrega toda hora o timer nunca chegava antes de o cache vencer (27/12/2026).
    quando = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() + minutos * 60))
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unidade}",
                    f"--on-calendar={quando}", "--timer-property=AccuracySec=1s", *env, *cmd], capture_output=True, timeout=10)


def agendar_ocioso(d, st, raiz):
    """Stop: agenda a conferência de ociosidade (substitui a anterior desta sessão)."""
    minimo = env_int("LONGRUN_OCIOSO_TOKENS", env_int("LONGRUN_PAUSA_TOKENS", 150_000))
    if os.environ.get("LONGRUN_HEADLESS") or not minimo or not raiz_handoff(raiz):
        return
    t = d.get("transcript_path", "")
    tok, _ = uso_contexto(t)
    if tok < minimo:
        return
    agora = time.time()
    st["ultimo_stop"] = agora
    sid = d.get("session_id", "")
    agendar(unidade_de(sid), env_int("LONGRUN_OCIOSO_MIN", 45),
            [sys.executable, str(pathlib.Path(__file__).resolve()), "--ocioso", sid, t, d.get("cwd", ""), str(agora)])


def modelo_da_sessao(transcript):
    linhas, _ = fim_transcricao(transcript)
    for ln in reversed(linhas):
        if b'"model"' in ln:
            try:
                m = (json.loads(ln).get("message") or {}).get("model")
            except ValueError:
                continue
            if m and not m.startswith("<"):
                return m
    return ""


PROMPT_OCIOSO = ("A sessão ficou parada {min} min. TAREFA ÚNICA: grave o handoff desta sessão com a skill session-handoff, "
                 "rodando python3 {grava} --raiz {raiz} --assunto <o mesmo assunto que esta sessão já usou; veja o índice em "
                 "{raiz}/handoffs/latest.md> com o corpo pelo stdin (heredoc). Não continue nenhuma outra tarefa, não edite outros "
                 "arquivos, não faça push, não envie mensagens nem chame APIs. No fim responda só: Handoff atualizado: <arquivo>.")
PROMPT_CENTRAL = (" O projeto desta sessão ({proj}) não tem a pasta handoffs/: grave no hub central ({raiz}), com um "
                  "assunto que diga o projeto (ex.: <projeto>-<tema>) e um --repo <caminho> para cada repositório onde o "
                  "trabalho aconteceu (veja os caminhos na conversa).")


def modo_ocioso(sid, transcript, cwd, ultimo_stop):
    d = {"session_id": sid, "transcript_path": transcript, "cwd": cwd}
    st, proj = carregar(d), raiz_de(cwd)
    raiz = raiz_handoff(proj) or proj
    minutos = env_int("LONGRUN_OCIOSO_MIN", 45)
    if st.get("ultimo_stop", 0) > ultimo_stop + 1:
        return log_ocioso(f"{sid[:8]} agendamento velho, ignorado")
    if not os.path.exists(transcript):
        return log_ocioso(f"{sid[:8]} transcrição sumiu")
    atividade = ultima_atividade(transcript) or os.path.getmtime(transcript)
    tok, _ = uso_contexto(transcript)
    # Só cobre o handoff gravado no FIM do trabalho (até 5 min antes da última resposta). Antes era
    # "30 min antes da última resposta": um handoff das 07:38 cobria um Stop das 08:06 e a meia hora final se perdia (1.8.6).
    desde = ultimo_stop - COBERTURA_MIN * 60
    ja =bool(handoff_gravado(transcript, desde, raiz)) or (st.get("handoff_ocioso") or {}).get("t", 0) >= desde
    ok, motivo = decidir_ocioso(time.time(), ultimo_stop, atividade, tok, env_int("LONGRUN_OCIOSO_TOKENS", env_int("LONGRUN_PAUSA_TOKENS", 150_000)), ja,
                                env_int("LONGRUN_CACHE_MIN", 55))
    log_ocioso(f"{sid[:8]} {pathlib.Path(raiz).name} {tok // 1000} mil: {motivo}")
    if not ok:
        return
    antes = ultimo_handoff(raiz)
    marca = antes.stat().st_mtime if antes else 0
    cmd = os.environ.get("LONGRUN_CLAUDE_CMD")
    if not cmd:   # trava de cota compartilhada (tools/cota.py): sem cota, nem abre a cópia
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        from cota import travada
        motivo = travada("claude")
        if motivo:
            return log_ocioso(f"{sid[:8]} cópia adiada: {motivo}")
    if cmd:
        args = cmd.split()
    else:
        args = ["claude", "-p", "--resume", sid, "--fork-session", "--permission-mode", "default",
                "--allowedTools", f"Bash(python3 {GRAVA}:*)", "Bash(git status:*)", "Bash(git log:*)",
                "Bash(git diff:*)", "Read", "Grep", "Glob"]
        modelo = modelo_da_sessao(transcript)
        if modelo:
            args += ["--model", modelo]
    try:
        pedido = PROMPT_OCIOSO.format(min=minutos, grava=GRAVA, raiz=raiz)
        if raiz != proj:
            pedido += PROMPT_CENTRAL.format(proj=proj, raiz=raiz)
        r = subprocess.run(args, input=pedido, capture_output=True, text=True,
                           cwd=cwd, timeout=20 * 60, env={**os.environ, "LONGRUN_HEADLESS": "1"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return log_ocioso(f"{sid[:8]} cópia falhou: {e}")
    novo = ultimo_handoff(raiz)
    if not novo or novo.stat().st_mtime <= marca:
        return log_ocioso(f"{sid[:8]} cópia terminou ({r.returncode}) sem handoff novo: {(r.stdout or r.stderr)[-200:]!r}")
    st = carregar(d)
    # no hub central, caminho absoluto: o aviso e o /prime rodam no projeto da sessão, não no wifi
    st["handoff_ocioso"] = {"t": time.time(), "arquivo": str(novo.relative_to(raiz)) if raiz == proj else str(novo)}
    salvar(d, st)
    log_ocioso(f"{sid[:8]} handoff gravado: {novo.relative_to(raiz)}")


def emitir(ev, ctx=None, aviso=None):
    out = {}
    if ctx:
        out["hookSpecificOutput"] = {"hookEventName": ev, "additionalContext": ctx}
    if aviso:
        out["systemMessage"] = aviso
    if out:
        saida(out)


def pos_compact(d, st, raiz, extra_base):
    st["compactacoes"] = st.get("compactacoes", 0) + 1
    st["nivel"] = 0
    if not handoff_gravado(d.get("transcript_path", ""), time.time() - 30 * 60, raiz):
        pedir_handoff(st, raiz)  # com handoff recente basta relê-lo; sem, a conferência cobra
    n = st["compactacoes"]
    if n >= 3:
        return (extra_base + f" Esta é a {n}ª compactação desta sessão: depois do handoff, continue a tarefa em curso; "
                "quando ela terminar, sugira ao usuário sessão nova (/clear + /prime), porque cada resumo perde detalhe."), \
            f"{n}ª compactação: ao fim da tarefa, hora de /clear + /prime."
    return extra_base, None


def medir_pausa(d, st, raiz):
    """No reenvio que passa pelo bloqueio da pausa: pede a medição (modo continuada) uma vez por pausa."""
    lib = st.get("pausa_liberada")
    if d.get("hook_event_name") != "UserPromptSubmit" or not lib or st.get("pausa_medida") == lib:
        return ""
    st["pausa_medida"] = lib
    medir = pedido_medir(d, raiz, "continuada", uso_contexto(d.get("transcript_path", ""))[0])
    # 1.12.7: o aviso do bloqueio só aparece para o usuário; no reenvio o agente não sabia de nada e não explicava
    # (Nei, 30/11/2026: "quando eu mando continuar ele não apresentou o porquê").
    avisa = (f"O usuário reenviou esta mensagem depois do bloqueio da pausa: a sessão estava parada desde {hora(lib)} "
             "e o cache tinha vencido (o aviso do bloqueio aparece só para ele). Comece a resposta dizendo isso em uma linha.")
    t = d.get("transcript_path", "")
    # 1.13.8: o handoff gravado sozinho pela cópia ociosa (--fork-session) fica na transcrição da CÓPIA, não nesta;
    # sem olhar st["handoff_ocioso"] o hook mandava gravar de novo (Nei, 04/12/2026: "ta errado vc gravar o handoff
    # se já está comprimido e já tinha um handoff").
    auto = st.get("handoff_ocioso") or {}
    rel_auto = auto.get("arquivo", "")
    if rel_auto and auto.get("t", 0) >= lib and (pathlib.Path(raiz) / rel_auto).is_file():
        avisa += (f" O handoff desta pausa já foi gravado sozinho às {hora(auto['t'])} ({rel_auto}): NÃO grave outro. "
                  "Se precisar de contexto, releia esse arquivo e siga o pedido.")
    elif not meu_handoff(t, raiz) and not meu_handoff(t, raiz_handoff(raiz) or raiz):
        # Nei, 27/12/2026: gravar na volta não poupa nada (o cache já venceu) e, sem /clear, é só gasto e demora.
        avisa += (" Esta sessão não tem handoff gravado: NÃO grave agora; atenda o pedido direto e termine lembrando em uma "
                  "linha que, se o usuário for dar /clear, dá para rodar /session-handoff antes.")
    return juntar(avisa, medir)


def aviso_ocioso(d, st, raiz):
    """Linha visível (sem bloquear) na 1ª mensagem depois de um handoff gravado sozinho por ociosidade, para quem
    volta antes de 1 h (o bloqueio da pausa não aparece): diz quando foi e deixa /clear + /prime <arquivo> pronto."""
    if d.get("hook_event_name") != "UserPromptSubmit":
        return None
    auto = st.get("handoff_ocioso") or {}
    t, rel = auto.get("t", 0), auto.get("arquivo", "")
    if not t or not rel or t <= st.get("ocioso_avisado", 0):
        return None
    st["ocioso_avisado"] = t
    if not (pathlib.Path(raiz) / rel).is_file():  # rel absoluto (hub central): o / do pathlib usa o absoluto
        return None
    return (f"Handoff gravado sozinho às {hora(t)} enquanto a sessão estava parada. Para seguir aqui, nada a fazer; "
            f"para recomeçar limpo:\n/clear\n/prime {rel}")


def juntar(*partes):
    return " ".join(p.strip() for p in partes if p and p.strip()) or None


def sem_longrun(d, ev, st, raiz):
    """Sessão comum: handoff nas faixas 2 e 3 e depois de compactar, com conferência."""
    if ev == "SessionStart":
        if d.get("source") == "compact":
            ctx, aviso = pos_compact(d, st, raiz, HANDOFF_POS_COMPACT)
            salvar(d, st)
            emitir(ev, juntar(pedido_medir(d, raiz, "compactada"), ctx), aviso)
        elif d.get("source") == "resume":
            emitir(ev, juntar(pedido_medir(d, raiz, "retomada", uso_contexto(d.get("transcript_path", ""))[0])))
        return
    if ev not in ("PostToolUse", "UserPromptSubmit"):
        return
    bloqueio = pausa(d, st)
    if bloqueio:
        salvar(d, st)
        saida({"decision": "block", "reason": bloqueio})
    medir = medir_pausa(d, st, raiz)
    ctx_c, aviso_c = conferir_handoff(d, st, raiz)
    ctx_c = juntar(medir, ctx_c)
    aviso_o = aviso_ocioso(d, st, raiz)
    aviso_c = juntar(aviso_o, aviso_c)
    nivel, pct, tok, janela = subiu_faixa(d, st)
    marco = passou_handoff(st, tok)
    if nivel >= 2 or marco:
        pedir_handoff(st, raiz)
        medida = f"Contexto em {pct:.0f}% do ponto de compactação ({tok // 1000} mil de {janela // 1000} mil tokens)."
        if nivel < 2:
            ctx = f"{medida} Passou de {marco // 1000} mil tokens: terminada a ação em curso, " + HANDOFF
        elif nivel == 2:
            ctx = f"{medida} Terminada a ação em curso, " + HANDOFF
        else:
            ctx = (f"{medida} " + HANDOFF.replace(" Depois avise em uma linha que gravou e continue o trabalho.", "") + SEGUIR)
        ctx = juntar(medir, ctx)
        salvar(d, st)
        emitir(ev, ctx, juntar(aviso_o, f"Contexto em {pct:.0f}% do ponto de compactação: o agente vai gravar o handoff."))
    salvar(d, st)
    emitir(ev, ctx_c, aviso_c)


def main():
    global AVISOS, REINICIO
    if len(sys.argv) == 6 and sys.argv[1] == "--ocioso":
        return modo_ocioso(sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]))
    try:
        d = json.load(sys.stdin)
    except ValueError:
        return
    if d.get("hook_event_name") == "SessionStart":
        AVISOS = avisos_terminal()
        REINICIO = reinicio(d) if AVISOS else ()
    tratar(d)
    if AVISOS:  # nenhum ramo emitiu: os avisos saem sozinhos
        saida({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ""}})


def tratar(d):
    if os.environ.get("LONGRUN_DEBUG"):
        with open(os.environ["LONGRUN_DEBUG"], "a") as f:
            f.write(json.dumps(d, ensure_ascii=False)[:600] + "\n")
    ev, cwd = d.get("hook_event_name", ""), d.get("cwd", "")
    if not cwd or not os.path.isdir(cwd):
        return
    raiz = raiz_de(cwd)
    if ev == "SessionStart" and d.get("source") not in ("clear", "compact", "resume"):
        return  # startup: só os avisos do terminal (main)
    if ev == "SessionStart" and d.get("source") == "clear":
        return ao_limpar(d, raiz)
    st = carregar(d)
    if ev == "Stop":
        motivo = continuo(d, st, raiz)
        agendar_ocioso(d, st, raiz)
        salvar(d, st)
        if motivo:
            saida({"decision": "block", "reason": motivo})
        return
    pastas = ativas(raiz)
    if not pastas:
        return sem_longrun(d, ev, st, raiz)
    lista = ", ".join(pastas)

    if ev == "PreCompact":
        saida({"systemMessage": f"Execução longa ativa ({lista}): a compactação vai resumir o histórico. "
                                "Garanta que state.md, progress.md e canal.md estão atualizados."})

    if ev == "SessionStart":
        extra, aviso = ("", None)
        if d.get("source") == "compact":
            extra, aviso = pos_compact(d, st, raiz, " " + HANDOFF_POS_COMPACT)
            salvar(d, st)
            medir = pedido_medir(d, raiz, "compactada")
        else:
            medir = pedido_medir(d, raiz, "retomada", uso_contexto(d.get("transcript_path", ""))[0])
        emitir(ev, medir + f"EXECUÇÃO LONGA ATIVA neste projeto ({lista}). O contexto foi compactado ou a sessão foi retomada: "
               "antes de qualquer ação, releia goal.md → state.md → plan.md → canal.md e as últimas linhas de "
               "progress.md e failures.md dessa pasta, e continue do primeiro item pendente sem reabrir o que já está feito."
               + extra, aviso)
        return

    if ev not in ("PostToolUse", "UserPromptSubmit"):
        return
    bloqueio = pausa(d, st)
    if bloqueio:
        salvar(d, st)
        saida({"decision": "block", "reason": bloqueio})
    medir = medir_pausa(d, st, raiz)
    ctx_c, aviso_c = conferir_handoff(d, st, raiz)
    ctx_c = juntar(medir, ctx_c)
    aviso_o = aviso_ocioso(d, st, raiz)
    aviso_c = juntar(aviso_o, aviso_c)
    nivel, pct, tok, janela = subiu_faixa(d, st)
    marco = passou_handoff(st, tok)
    if not nivel and not marco:
        salvar(d, st)
        emitir(ev, ctx_c, aviso_c)
        return
    if nivel >= 2 or marco:
        pedir_handoff(st, raiz)
    salvar(d, st)

    canal = " e ".join(f"{p}/canal.md" for p in pastas)
    medida = f"Contexto em {pct:.0f}% do ponto de compactação ({tok // 1000} mil de {janela // 1000} mil tokens)."
    msgs = {
        1: (f"{medida} FAIXA 1 de 3: antes de seguir, acrescente em {canal} o que você precisaria se o histórico "
            "sumisse agora — fatos descobertos, aprendizados, glossário, armadilhas, onde estão as coisas. Só acrescentar. "
            "Depois continue o trabalho normalmente.", None),
        2: (f"{medida} FAIXA 2 de 3: atualize state.md, progress.md e {canal}; termine a unidade de trabalho atual "
            "e grave o handoff agora (skill session-handoff, sem esperar pedido); depois avise o usuário que é hora de rodar /compact (compactar cedo resume melhor do que o automático perto do limite).",
            f"Execução longa em {pct:.0f}% do ponto de compactação: hora de /compact (o agente foi avisado)."),
        3: (f"{medida} FAIXA 3 de 3: não abra trabalho novo. Atualize state.md, progress.md e {canal} e peça ao usuário: "
            "/session-handoff, sessão nova e /prime (ou releitura da pasta longrun/) ao fim da unidade em curso, sem largá-la no meio. Sem humano por perto, siga só até o próximo checkpoint.",
            f"Execução longa em {pct:.0f}% do ponto de compactação: hora de /session-handoff + sessão nova + /prime."),
    }
    if not nivel:  # só o marco de 150 mil (+50 mil): handoff e segue
        msgs[0] = (f"{medida} Passou de {marco // 1000} mil tokens: atualize state.md e progress.md e, terminada a ação em curso, "
                   + HANDOFF, None)
    elif nivel == 1 and marco:
        msgs[1] = (msgs[1][0] + f" Passou também de {marco // 1000} mil tokens: " + HANDOFF, None)
    ctx, aviso = msgs[min(nivel, 3)]
    emitir(ev, juntar(medir, ctx), juntar(aviso_o, aviso))


if __name__ == "__main__":
    main()
