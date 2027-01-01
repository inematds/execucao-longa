"""Testes do hook-longrun: faixas sobre o teto, handoff conferido, compactações, pausa e /clear."""
import json, os, pathlib, subprocess, sys, time, datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOK = ROOT / "tools" / "hook-longrun.py"


def iso(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def assistente(tokens, quando=None, model="claude-opus-5-5"):
    return {"type": "assistant", "timestamp": iso(quando or time.time()),
            "message": {"model": model, "content": [{"type": "text", "text": "ok"}],
                        "usage": {"input_tokens": 10, "cache_read_input_tokens": tokens - 10, "cache_creation_input_tokens": 0}}}


def escrita(rel, quando=None):
    return {"type": "assistant", "timestamp": iso(quando or time.time()),
            "message": {"model": "claude-opus-5-5", "content": [
                {"type": "tool_use", "name": "Write", "input": {"file_path": f"/x/{rel}", "content": "..."}}]}}


class Ambiente:
    def __init__(self, tmp, handoffs=True):
        self.proj = tmp / "proj"
        self.proj.mkdir()
        if handoffs:
            (self.proj / "handoffs" / "history").mkdir(parents=True)
        self.estado = tmp / "estado"
        self.tr = tmp / "t.jsonl"
        self.tr.write_text("")
        (tmp / "cfg").mkdir(exist_ok=True)
        self.env = {"LONGRUN_AGENDAR_ARQ": str(tmp / "agenda.jsonl"), "CLAUDE_CONFIG_DIR": str(tmp / "cfg")}

    def linhas(self, *regs):
        with open(self.tr, "a") as f:
            for r in regs:
                f.write(json.dumps(r) + "\n")

    def run(self, ev, **extra):
        d = {"hook_event_name": ev, "cwd": str(self.proj), "session_id": "s1", "transcript_path": str(self.tr), **extra}
        env = {**os.environ, "LONGRUN_ESTADO": str(self.estado), **self.env}
        env.pop("LONGRUN_JANELA", None)
        env.pop("CLAUDE_CODE_AUTO_COMPACT_WINDOW", None)
        r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(d), capture_output=True, text=True, env=env, timeout=30)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else {}


def ctx(out):
    return (out.get("hookSpecificOutput") or {}).get("additionalContext", "")


def test_faixa2_dispara_sobre_o_ponto_de_compactacao(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(730_000))  # 75% do ponto de compactação (~967 mil); com o teto antigo de 225 mil seria 324%
    out = a.run("PostToolUse")
    assert "grave o handoff AGORA" in ctx(out)
    assert a.run("PostToolUse") == {}  # uma vez por faixa


def test_abaixo_da_faixa_nao_avisa(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_HANDOFF_TOKENS"] = "0"  # mede só as faixas; o marco de 150 mil tem teste próprio
    a.linhas(assistente(520_000))
    assert a.run("PostToolUse") == {}


def test_handoff_conferido(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(730_000))
    a.run("PostToolUse")
    rel = "handoffs/history/2026-10-15T050000Z.md"
    (a.proj / rel).write_text("x" * 300)
    a.linhas(escrita(rel))
    out = a.run("PostToolUse")
    assert "Handoff conferido" in out.get("systemMessage", "")


def test_handoff_pelo_script_conferido(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(730_000))
    a.run("PostToolUse")
    (a.proj / "handoffs/history/2026-10-15T050000Z-x.md").write_text("x" * 300)
    a.linhas({"type": "assistant", "timestamp": iso(time.time()), "message": {"model": "claude-opus-5-5", "content": [
        {"type": "tool_use", "name": "Bash",
         "input": {"command": "python3 ~/.claude/skills/session-handoff/scripts/handoff-grava.py --assunto x <<EOF"}}]}})
    assert "Handoff conferido" in a.run("PostToolUse").get("systemMessage", "")


def test_handoff_vazio_nao_conta(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(730_000))
    a.run("PostToolUse")
    rel = "handoffs/history/2026-10-15T050000Z.md"
    (a.proj / rel).write_text("curto")
    a.linhas(escrita(rel))
    assert "conferido" not in a.run("PostToolUse").get("systemMessage", "")


def test_cobra_e_depois_desiste(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(730_000))
    a.run("PostToolUse")
    saidas = [a.run("PostToolUse") for _ in range(30)]
    cobrancas = [o for o in saidas if "AINDA NÃO FOI GRAVADO" in ctx(o)]
    desistiu = [o for o in saidas if "NÃO foi gravado" in o.get("systemMessage", "")]
    assert len(cobrancas) == 2 and len(desistiu) == 1


def test_sem_pasta_handoffs_nao_cobra(tmp_path):
    a = Ambiente(tmp_path, handoffs=False)
    a.linhas(assistente(730_000))
    a.run("PostToolUse")
    assert all(a.run("PostToolUse") == {} for _ in range(20))


def test_terceira_compactacao_pede_sessao_nova(tmp_path):
    a = Ambiente(tmp_path)
    outs = [a.run("SessionStart", source="compact") for _ in range(3)]
    assert "sessão nova" not in ctx(outs[1])
    assert "3ª compactação" in ctx(outs[2]) and "/clear" in outs[2].get("systemMessage", "")


def test_pausa_bloqueia_uma_vez(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(200_000, quando=time.time() - 2 * 3600))
    out = a.run("UserPromptSubmit", prompt="oi")
    assert out.get("decision") == "block" and "cache venceu" in out["reason"]
    assert a.run("UserPromptSubmit", prompt="oi").get("decision") is None  # reenviar passa


def test_reenvio_depois_da_pausa_avisa_o_agente_sem_mandar_gravar(tmp_path):
    """1.12.7: o aviso do bloqueio só aparecia ao usuário; no reenvio o agente agora sabe; sem handoff, atende o pedido sem gravar."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(200_000, quando=time.time() - 2 * 3600))
    assert a.run("UserPromptSubmit", prompt="oi").get("decision") == "block"
    texto = ctx(a.run("UserPromptSubmit", prompt="oi"))
    assert "reenviou" in texto and "NÃO grave agora" in texto
    assert "reenviou" not in ctx(a.run("UserPromptSubmit", prompt="oi"))  # uma vez só por pausa


def test_reenvio_com_handoff_ocioso_nao_pede_outro(tmp_path):
    """1.13.8: o handoff da cópia ociosa fica na transcrição da cópia; o reenvio não pode mandar gravar de novo."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(200_000, quando=time.time() - 2 * 3600))
    assert a.run("UserPromptSubmit", prompt="oi").get("decision") == "block"
    rel = "handoffs/history/2026-12-04T015229Z-x.md"
    (a.proj / rel).write_text("a" * 300)
    arq = a.estado / "s1"
    st = json.loads(arq.read_text())
    st["handoff_ocioso"] = {"t": time.time() - 3600, "arquivo": rel}
    arq.write_text(json.dumps(st))
    texto = ctx(a.run("UserPromptSubmit", prompt="oi"))
    assert "reenviou" in texto and "NÃO grave agora" not in texto and "NÃO grave outro" in texto and rel in texto


def test_pausa_curta_ou_contexto_pequeno_nao_bloqueia(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(200_000, quando=time.time() - 20 * 60))
    assert a.run("UserPromptSubmit", prompt="oi").get("decision") is None
    (tmp_path / "b").mkdir()
    b = Ambiente(tmp_path / "b")
    b.linhas(assistente(90_000, quando=time.time() - 3 * 3600))
    assert b.run("UserPromptSubmit", prompt="oi").get("decision") is None


def test_clear_aponta_ultimo_handoff(tmp_path):
    a = Ambiente(tmp_path)
    (a.proj / "handoffs/history/2026-10-15T010000Z.md").write_text("a" * 300)
    out = a.run("SessionStart", source="clear")
    assert "handoffs/history/2026-10-15T010000Z.md" in ctx(out)


def test_clear_lista_indice_de_abertos(tmp_path):
    a = Ambiente(tmp_path)
    h = a.proj / "handoffs/history"
    (h / "2026-10-15T010000Z-rea-es.md").write_text("a" * 300)
    (h / "2026-10-15T020000Z-cerebro.md").write_text("b" * 300)
    (a.proj / "handoffs/latest.md").write_text(
        "# Handoffs\n\n<!-- handoff-indice:inicio -->\n"
        "- `cerebro` · handoffs/history/2026-10-15T020000Z-cerebro.md · 15/10 02:00\n"
        "- `rea-es` · handoffs/history/2026-10-15T010000Z-rea-es.md · 15/10 01:00\n"
        "<!-- handoff-indice:fim -->\n")
    c = ctx(a.run("SessionStart", source="clear"))
    assert "cerebro → handoffs/history/2026-10-15T020000Z-cerebro.md" in c and "rea-es →" in c


def test_clear_usa_indice_txt_se_latest_foi_sobrescrito(tmp_path):
    a = Ambiente(tmp_path)
    (a.proj / "handoffs/history/2026-10-15T010000Z-rea-es.md").write_text("a" * 300)
    (a.proj / "handoffs/latest.md").write_text("# Handoff antigo\n" + "x" * 300)
    (a.proj / "handoffs/indice.txt").write_text(
        "- `rea-es` · handoffs/history/2026-10-15T010000Z-rea-es.md · 15/10 01:00\n")
    assert "rea-es → handoffs/history/2026-10-15T010000Z-rea-es.md" in ctx(a.run("SessionStart", source="clear"))


def test_clear_avisa_carimbo_inventado_so_no_futuro(tmp_path):
    a = Ambiente(tmp_path)
    h = a.proj / "handoffs/history"
    futuro = h / "2099-01-01T120000Z-x.md"
    futuro.write_text("a" * 300)
    velho = h / "2001-01-01T000000Z-y.md"  # clone renova o mtime: nome antigo é normal
    velho.write_text("a" * 300)
    c = ctx(a.run("SessionStart", source="clear"))
    assert "inventado" in c and futuro.name in c and velho.name not in c.split("inventado")[1]


def test_estado_antigo_numero_puro(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_HANDOFF_TOKENS"] = "0"  # mede só as faixas; o marco de 150 mil tem teste próprio
    a.estado.mkdir()
    (a.estado / "s1").write_text("2")
    a.linhas(assistente(730_000))
    assert a.run("PostToolUse") == {}  # já estava na faixa 2


def test_continuo_pede_uma_vez_e_respeita_intervalo(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_CONTINUO_TOKENS"] = "200000"  # modo antigo, desligado por padrão desde 1.5.1
    a.linhas(assistente(260_000))
    out = a.run("Stop")
    assert out.get("decision") == "block" and "Handoff contínuo" in out["reason"]
    assert a.run("Stop") == {}  # 1 pedido a cada 30 min


def test_continuo_nao_repete_quando_o_stop_ja_fez_continuar(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_CONTINUO_TOKENS"] = "200000"  # modo antigo, desligado por padrão desde 1.5.1
    a.linhas(assistente(260_000))
    assert a.run("Stop", stop_hook_active=True) == {}


def test_continuo_pula_com_handoff_recente_ou_contexto_pequeno(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_CONTINUO_TOKENS"] = "200000"  # modo antigo, desligado por padrão desde 1.5.1
    rel = "handoffs/history/2026-10-15T060000Z.md"
    (a.proj / rel).write_text("x" * 300)
    a.linhas(assistente(260_000), escrita(rel))
    assert a.run("Stop") == {}
    (tmp_path / "b").mkdir()
    b = Ambiente(tmp_path / "b")
    b.env["LONGRUN_CONTINUO_TOKENS"] = "200000"
    b.linhas(assistente(100_000))
    assert b.run("Stop") == {}
    (tmp_path / "c").mkdir()
    c = Ambiente(tmp_path / "c", handoffs=False)
    c.env["LONGRUN_CONTINUO_TOKENS"] = "200000"
    c.linhas(assistente(260_000))
    assert c.run("Stop") == {}


def test_continuo_depois_confere_o_handoff(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_HANDOFF_TOKENS"] = "0"  # mede só as faixas; o marco de 150 mil tem teste próprio
    a.env["LONGRUN_CONTINUO_TOKENS"] = "200000"  # modo antigo, desligado por padrão desde 1.5.1
    a.linhas(assistente(255_000))
    a.run("Stop")
    rel = "handoffs/history/2026-10-15T070000Z.md"
    (a.proj / rel).write_text("x" * 300)
    a.linhas(escrita(rel))
    assert "Handoff conferido" in a.run("PostToolUse").get("systemMessage", "")


def test_longrun_faixa1_no_teto(tmp_path):
    a = Ambiente(tmp_path)
    lr = a.proj / "longrun" / "x"
    lr.mkdir(parents=True)
    (lr / "state.md").write_text("em andamento")
    a.linhas(assistente(520_000))
    assert "FAIXA 1 de 3" in ctx(a.run("PostToolUse"))


def test_faixa3_nao_manda_parar_a_tarefa(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(860_000))
    texto = ctx(a.run("PostToolUse"))
    assert "CONTINUE a tarefa" in texto and "Não abra trabalho novo" not in texto
    assert texto.count("Depois avise") == 1


def test_teto_antigo_nao_dispara_mais(tmp_path):
    a = Ambiente(tmp_path)
    a.env["LONGRUN_HANDOFF_TOKENS"] = "0"  # mede só as faixas; o marco de 150 mil tem teste próprio
    a.linhas(assistente(200_000))  # 21%: em 1.2.x virava faixa 3 (89% de 225 mil)
    assert a.run("PostToolUse") == {}


def test_pos_compactacao_com_handoff_recente_nao_cobra(tmp_path):
    a = Ambiente(tmp_path)
    rel = "handoffs/history/2026-10-15T080000Z.md"
    (a.proj / rel).write_text("x" * 300)
    a.linhas(assistente(30_000), escrita(rel))
    out = a.run("SessionStart", source="compact")
    assert "releia" in ctx(out)
    assert all("AINDA NÃO FOI GRAVADO" not in ctx(a.run("PostToolUse")) for _ in range(12))


# ---------- 1.5.1: handoff por ociosidade (agenda no Stop, grava numa cópia da sessão se ficar parada) ----------
import importlib.util

_spec = importlib.util.spec_from_file_location("hook", HOOK)
hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook)


def agenda(tmp_path):
    arq = tmp_path / "agenda.jsonl"
    return [json.loads(l) for l in arq.read_text().splitlines()] if arq.exists() else []


def test_ocioso_agenda_em_toda_faixa_que_a_pausa_bloqueia(tmp_path):
    """1.13.9: 187 mil (google-free, 06/12/2026) era bloqueado pela pausa (≥150 mil) mas não agendava o handoff (≥200 mil)."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(187_000))
    a.run("Stop")
    assert len(agenda(tmp_path)) == 1


def test_stop_nao_interrompe_mais_quem_trabalha(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(285_000))
    assert a.run("Stop") == {}  # sem "block": o pedido no meio do trabalho acabou
    [ag] = agenda(tmp_path)
    assert ag["minutos"] == 45 and ag["unidade"].startswith("longrun-ocioso-") and "--ocioso" in ag["cmd"]


def test_stop_nao_agenda_com_contexto_pequeno_sem_handoffs_ou_na_copia(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(120_000))
    a.run("Stop")
    (tmp_path / "b").mkdir()
    b = Ambiente(tmp_path / "b", handoffs=False)
    b.env["LONGRUN_HANDOFF_CENTRAL"] = str(tmp_path / "sem-hub")  # sem handoffs/ e sem hub central: não agenda
    b.linhas(assistente(285_000))
    b.run("Stop")
    (tmp_path / "c").mkdir()
    c = Ambiente(tmp_path / "c")
    c.env["LONGRUN_HEADLESS"] = "1"  # a própria cópia não agenda outra
    c.linhas(assistente(285_000))
    c.run("Stop")
    assert agenda(tmp_path) == [] and agenda(tmp_path / "b") == [] and agenda(tmp_path / "c") == []


def test_stop_sem_handoffs_agenda_no_hub_central(tmp_path):
    """1.12.7: projeto sem handoffs/ agenda o handoff por ociosidade no hub central (wifi/handoffs)."""
    hub = tmp_path / "hub"
    (hub / "handoffs" / "history").mkdir(parents=True)
    (tmp_path / "b").mkdir()
    b = Ambiente(tmp_path / "b", handoffs=False)
    b.env["LONGRUN_HANDOFF_CENTRAL"] = str(hub)
    b.linhas(assistente(285_000))
    b.run("Stop")
    [ag] = agenda(tmp_path / "b")
    assert "--ocioso" in ag["cmd"]


def test_raiz_handoff_e_prompt_central(tmp_path, monkeypatch):
    import importlib.util
    hub = tmp_path / "hub"
    (hub / "handoffs").mkdir(parents=True)
    monkeypatch.setenv("LONGRUN_HANDOFF_CENTRAL", str(hub))
    spec = importlib.util.spec_from_file_location("hl", str(pathlib.Path(__file__).resolve().parents[1] / "tools/hook-longrun.py"))
    hl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hl)
    proj = tmp_path / "proj"
    proj.mkdir()
    assert hl.raiz_handoff(str(proj)) == str(hub)
    (proj / "handoffs").mkdir()
    assert hl.raiz_handoff(str(proj)) == str(proj)
    assert "--raiz" in hl.PROMPT_OCIOSO and "{raiz}" in hl.PROMPT_CENTRAL


def test_decidir_ocioso():
    t0 = 1_000_000.0
    agora = t0 + 30 * 60
    assert hook.decidir_ocioso(agora, t0, t0 + 10, 300_000, 200_000, False)[0] is True
    assert "andou" in hook.decidir_ocioso(agora, t0, t0 + 600, 300_000, 200_000, False)[1]
    assert "venceu" in hook.decidir_ocioso(t0 + 56 * 60, t0, t0, 300_000, 200_000, False)[1]
    assert "pequeno" in hook.decidir_ocioso(agora, t0, t0, 150_000, 200_000, False)[1]
    assert "recente" in hook.decidir_ocioso(agora, t0, t0, 300_000, 200_000, True)[1]


def _rodar_ocioso(a, tmp_path, ultimo_stop, stub):
    env = {**os.environ, "LONGRUN_ESTADO": str(a.estado), "LONGRUN_CLAUDE_CMD": f"{sys.executable} {stub}", "HOME": str(tmp_path), "CLAUDE_CONFIG_DIR": str(tmp_path)}
    r = subprocess.run([sys.executable, str(HOOK), "--ocioso", "s1", str(a.tr), str(a.proj), str(ultimo_stop)],
                       capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0, r.stderr


def _stub(tmp_path):
    stub = tmp_path / "stub.py"
    stub.write_text("import pathlib,sys,time\nsys.stdin.read()\n"
                    "p=pathlib.Path('handoffs/history')/time.strftime('%Y-%m-%dT%H%M%SZ-x.md');p.write_text('x'*300)\n"
                    "print('Handoff atualizado:',p)\n")
    return stub


def test_ocioso_grava_na_copia_e_registra(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(285_000, quando=time.time() - 31 * 60))
    parado = time.time() - 31 * 60
    os.utime(a.tr, (parado, parado))
    a.run("Stop")  # registra ultimo_stop agora; o teste usa o valor gravado
    st = json.loads(next(a.estado.iterdir()).read_text())
    os.utime(a.tr, (st["ultimo_stop"] - 5, st["ultimo_stop"] - 5))
    _rodar_ocioso(a, tmp_path, st["ultimo_stop"], _stub(tmp_path))
    st = json.loads(next(a.estado.iterdir()).read_text())
    assert st["handoff_ocioso"]["arquivo"].startswith("handoffs/history/")


def test_ocioso_nao_grava_se_a_sessao_andou_ou_agendamento_velho(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(285_000))
    a.run("Stop")
    st = json.loads(next(a.estado.iterdir()).read_text())
    stub = _stub(tmp_path)
    a.linhas({"type": "user", "timestamp": iso(st["ultimo_stop"] + 600),
              "message": {"role": "user", "content": "continua"}})  # o Nei mandou mensagem depois do Stop
    _rodar_ocioso(a, tmp_path, st["ultimo_stop"], stub)
    os.utime(a.tr, (st["ultimo_stop"], st["ultimo_stop"]))
    _rodar_ocioso(a, tmp_path, st["ultimo_stop"] - 100, stub)  # um Stop mais novo já reagendou
    assert list((a.proj / "handoffs" / "history").iterdir()) == []


def test_ocioso_grava_mesmo_com_linhas_sem_carimbo_depois_do_stop(tmp_path):
    """18/10/2026: o Claude Code acrescenta api-request-blob/cost-state sem timestamp depois da resposta; a data do
    arquivo mudava e o hook concluía 'a sessão andou' — o curso do-chat-ao-agente-v71 ficou sem handoff."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(600_000, quando=time.time() - 31 * 60))
    a.run("Stop")
    st = json.loads(next(a.estado.iterdir()).read_text())
    a.linhas({"type": "api-request-blob"}, {"type": "cost-state"})
    os.utime(a.tr, (st["ultimo_stop"] + 900, st["ultimo_stop"] + 900))
    _rodar_ocioso(a, tmp_path, st["ultimo_stop"], _stub(tmp_path))
    st = json.loads(next(a.estado.iterdir()).read_text())
    assert st["handoff_ocioso"]["arquivo"].startswith("handoffs/history/")


def test_ocioso_grava_mesmo_com_away_summary_e_exit_depois_do_stop(tmp_path):
    """1.8.6: o Claude Code grava system/away_summary (COM carimbo) 3–12 min depois da resposta quando o Nei troca
    de foco; e /exit grava linhas de comando local. Nada disso é trabalho: 7 sessões de 16/10 perderam o handoff."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(400_000, quando=time.time() - 31 * 60))
    a.run("Stop")
    st = json.loads(next(a.estado.iterdir()).read_text())
    a.linhas({"type": "system", "subtype": "away_summary", "timestamp": iso(st["ultimo_stop"] + 180)},
             {"type": "user", "timestamp": iso(st["ultimo_stop"] + 1200),
              "message": {"role": "user", "content": "<command-name>/exit</command-name>"}},
             {"type": "user", "timestamp": iso(st["ultimo_stop"] + 1200),
              "message": {"role": "user", "content": "<local-command-stdout>See ya!</local-command-stdout>"}})
    _rodar_ocioso(a, tmp_path, st["ultimo_stop"], _stub(tmp_path))
    st = json.loads(next(a.estado.iterdir()).read_text())
    assert st["handoff_ocioso"]["arquivo"].startswith("handoffs/history/")


def test_ocioso_regrava_se_o_handoff_e_anterior_ao_ultimo_trabalho(tmp_path):
    """1.8.6: handoff automático às 07:38, trabalho até 08:06, conferência às 08:36 dizia 'já há handoff recente'
    (janela de 30 min antes do Stop) e a meia hora final se perdeu. Agora só cobre até 5 min antes do Stop."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(480_000, quando=time.time() - 31 * 60))
    a.run("Stop")
    st = json.loads(next(a.estado.iterdir()).read_text())
    st["handoff_ocioso"] = {"t": st["ultimo_stop"] - 20 * 60, "arquivo": "handoffs/history/velho.md"}
    next(a.estado.iterdir()).write_text(json.dumps(st))
    _rodar_ocioso(a, tmp_path, st["ultimo_stop"], _stub(tmp_path))
    st = json.loads(next(a.estado.iterdir()).read_text())
    assert st["handoff_ocioso"]["arquivo"] != "handoffs/history/velho.md"


# --- 1.6.1: medição de retomada (perguntas-teste de memória × /prime) ---

NOTA = ROOT / "tools" / "nota-retomada.py"
SNAP_PT = "# Handoff\n\n## Perguntas-teste\n1. Qual é a tarefa atual? → x — fonte: `a.md`\n" + "linha\n" * 40


def com_perguntas(a, nome="2026-10-17T010000Z-x.md", desta_sessao=True):
    (a.proj / "handoffs/history" / nome).write_text(SNAP_PT)
    rel = f"handoffs/history/{nome}"
    if desta_sessao:  # a transcrição mostra a saída do handoff-grava.py desta sessão
        a.linhas({"type": "user", "timestamp": iso(time.time() - 3 * 3600), "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "g", "content": f"snapshot: {rel}"}]}})
    return rel


def test_compactacao_pede_respostas_de_memoria_antes_do_handoff(tmp_path):
    a = Ambiente(tmp_path)
    rel = com_perguntas(a)
    texto = ctx(a.run("SessionStart", source="compact"))
    assert "MEDIÇÃO DE RETOMADA (modo compactada)" in texto
    assert "de memória" in texto and "O que está pela metade?" in texto
    assert rel in texto and "nota-retomada.py" in texto and "--modo compactada" in texto
    assert texto.index("MEDIÇÃO") < texto.index("releia")  # mede antes de reler


def test_sem_secao_perguntas_nao_mede(tmp_path):
    a = Ambiente(tmp_path)
    (a.proj / "handoffs/history/2026-10-17T010000Z-x.md").write_text("# Handoff antigo\n" + "l\n" * 40)
    assert "MEDIÇÃO" not in ctx(a.run("SessionStart", source="compact"))


def test_resume_mede_como_retomada(tmp_path):
    a = Ambiente(tmp_path)
    com_perguntas(a)
    a.linhas(assistente(300_000))
    assert "(modo retomada)" in ctx(a.run("SessionStart", source="resume"))


def test_volta_da_pausa_mede_uma_vez_como_continuada(tmp_path):
    a = Ambiente(tmp_path)
    com_perguntas(a)
    a.linhas(assistente(200_000, quando=time.time() - 2 * 3600))
    assert a.run("UserPromptSubmit", prompt="oi").get("decision") == "block"
    texto = ctx(a.run("UserPromptSubmit", prompt="oi"))
    assert "(modo continuada)" in texto and "--tokens 200000" in texto
    assert "MEDIÇÃO" not in ctx(a.run("UserPromptSubmit", prompt="oi"))


def test_clear_pede_nota_do_prime(tmp_path):
    a = Ambiente(tmp_path)
    com_perguntas(a)
    texto = ctx(a.run("SessionStart", source="clear"))
    assert "--modo prime" in texto and "nota-retomada.py" in texto


def test_medir_desligado(tmp_path):
    a = Ambiente(tmp_path)
    com_perguntas(a)
    a.env["LONGRUN_MEDIR"] = "0"
    assert "MEDIÇÃO" not in ctx(a.run("SessionStart", source="compact"))
    assert "--modo prime" not in ctx(a.run("SessionStart", source="clear"))


def test_nota_retomada_registra_e_relata(tmp_path):
    env = {**os.environ, "LONGRUN_NOTAS": str(tmp_path / "notas.jsonl")}
    def nota(*args):
        r = subprocess.run([sys.executable, str(NOTA), *args], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        return r.stdout
    nota("--modo", "compactada", "--acertos", "3", "--snapshot", "handoffs/history/x.md", "--raiz", "/p", "--tokens", "250000")
    nota("--modo", "compactada", "--acertos", "5", "--snapshot", "handoffs/history/x.md", "--raiz", "/p")
    nota("--modo", "prime", "--acertos", "4", "--snapshot", "handoffs/history/x.md", "--raiz", "/p")
    linhas = (tmp_path / "notas.jsonl").read_text().splitlines()
    assert len(linhas) == 3 and json.loads(linhas[0])["acertos"] == 3
    rel = nota("--relatorio")
    assert "compactada" in rel and "80%" in rel and "prime" in rel
    r = subprocess.run([sys.executable, str(NOTA), "--modo", "x", "--acertos", "9"], capture_output=True, text=True, env=env)
    assert r.returncode != 0


def resultado_grava(rel, quando=None):
    return {"type": "user", "timestamp": iso(quando or time.time()),
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "x", "content": f"snapshot: {rel}\nlatest.md: 2 assunto(s)"}]}}


def test_pausa_aponta_o_handoff_desta_sessao_e_nao_o_mais_novo(tmp_path):
    a = Ambiente(tmp_path)
    hist = a.proj / "handoffs" / "history"
    meu, outro = "2026-10-17T100000Z-robot.md", "2026-10-17T110000Z-outro.md"
    (hist / meu).write_text("x" * 300)
    (hist / outro).write_text("x" * 300)  # gravado depois por outra sessão
    a.linhas(resultado_grava(f"handoffs/history/{meu}", quando=time.time() - 2 * 3600 - 60),
             assistente(200_000, quando=time.time() - 2 * 3600))
    out = a.run("UserPromptSubmit", prompt="oi")
    assert out.get("decision") == "block"
    assert f"\n/clear\n/prime handoffs/history/{meu}" in out["reason"] and outro not in out["reason"]


def test_pausa_sem_handoff_da_sessao_mantem_prime_simples(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(200_000, quando=time.time() - 2 * 3600))
    out = a.run("UserPromptSubmit", prompt="oi")
    assert "/prime handoffs/history/" not in out["reason"]
    assert "NENHUM handoff desta sessão" in out["reason"]


def test_nao_mede_contra_handoff_de_outra_sessao(tmp_path):
    a = Ambiente(tmp_path)
    com_perguntas(a, desta_sessao=False)  # gravado por outra sessão no mesmo projeto
    assert "MEDIÇÃO" not in ctx(a.run("SessionStart", source="compact"))
    a.linhas(assistente(200_000, quando=time.time() - 2 * 3600))
    assert a.run("UserPromptSubmit", prompt="oi").get("decision") == "block"
    assert "MEDIÇÃO" not in ctx(a.run("UserPromptSubmit", prompt="oi"))


def test_mede_contra_o_handoff_desta_sessao_mesmo_com_outro_mais_novo(tmp_path):
    a = Ambiente(tmp_path)
    meu = com_perguntas(a, "2026-10-17T010000Z-meu.md")
    com_perguntas(a, "2026-10-17T020000Z-outro.md", desta_sessao=False)
    texto = ctx(a.run("SessionStart", source="compact"))
    assert meu in texto and "Z-outro.md" not in texto


def _com_ocioso(a, quando):
    rel = "handoffs/history/2026-10-17T200000Z-auto.md"
    (a.proj / rel).write_text("x" * 300)
    a.estado.mkdir(exist_ok=True)
    (a.estado / "s1").write_text(json.dumps({"handoff_ocioso": {"t": quando, "arquivo": rel}}))
    return rel


def test_volta_antes_de_1h_mostra_linha_do_handoff_automatico_uma_vez(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(250_000, quando=time.time() - 40 * 60))
    rel = _com_ocioso(a, time.time() - 5 * 60)
    out = a.run("UserPromptSubmit", prompt="oi")
    assert out.get("decision") is None  # não bloqueia
    msg = out.get("systemMessage", "")
    assert "Handoff gravado sozinho" in msg and f"\n/clear\n/prime {rel}" in msg
    assert "Handoff gravado sozinho" not in a.run("UserPromptSubmit", prompt="oi").get("systemMessage", "")


def test_pausa_longa_cita_o_automatico_e_nao_repete_a_linha(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(250_000, quando=time.time() - 2 * 3600))
    rel = _com_ocioso(a, time.time() - 80 * 60)
    out = a.run("UserPromptSubmit", prompt="oi")
    assert out.get("decision") == "block" and rel in out["reason"]
    assert "Handoff gravado sozinho" not in a.run("UserPromptSubmit", prompt="oi").get("systemMessage", "")


def test_pausa_nao_bloqueia_aviso_automatico_nem_headless(monkeypatch):
    # 13/11/2026: o bloqueio da pausa matou a sessão headless do continua (ia-no-bolso ficou sem publicar)
    monkeypatch.setattr(hook, "ultima_resposta", lambda t: time.time() - 3 * 3600)
    monkeypatch.setattr(hook, "uso_contexto", lambda t: (300_000, None))
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    base = {"hook_event_name": "UserPromptSubmit", "transcript_path": "x", "cwd": "/tmp"}
    assert hook.pausa({**base, "prompt": "<task-notification>\n<status>completed</status>"}, {}) is None
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "sdk-cli")
    assert hook.pausa({**base, "prompt": "oi"}, {}) is None
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    monkeypatch.setattr(hook, "meu_handoff", lambda t, r: None)
    assert "cache venceu" in hook.pausa({**base, "prompt": "oi"}, {})


def test_janela_das_settings(tmp_path, monkeypatch):
    """1.11.7: autoCompactWindow das settings (topo e por modelo) vira o ponto de compactação das faixas."""
    import importlib.util as u
    sp = u.spec_from_file_location("hk", HOOK); hk = u.module_from_spec(sp); sp.loader.exec_module(hk)
    for k in ("LONGRUN_TETO", "CLAUDE_CODE_AUTO_COMPACT_WINDOW"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert hk.ponto_compactacao(1_000_000, "claude-opus-5-5") == 967_000
    (tmp_path / "settings.json").write_text(json.dumps({"autoCompactWindow": 400000}))
    assert hk.ponto_compactacao(1_000_000, "claude-opus-5-5") == 400_000
    (tmp_path / "settings.json").write_text(json.dumps({"autoCompactWindow": 400000,
        "modelSettings": {"claude-fable-5-2": {"autoCompactWindow": "300k"}}}))
    assert hk.ponto_compactacao(1_000_000, "claude-fable-5-2") == 300_000
    assert hk.ponto_compactacao(1_000_000, "claude-opus-5-5") == 400_000


def test_avisos_terminal_na_sessao_interativa_e_nao_no_claude_p(tmp_path):
    """1.13.7: as regras Terminei/Próximo/Sua resposta/pode fechar entram no SessionStart interativo, não no claude -p."""
    a = Ambiente(tmp_path)
    a.env["LONGRUN_AVISOS"] = ""
    a.env["CLAUDE_CODE_ENTRYPOINT"] = "cli"
    for src in ("startup", "clear", "resume", "compact"):
        assert "Terminei:" in ctx(a.run("SessionStart", source=src)), src
    a.env["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"  # claude -p
    assert "Terminei:" not in ctx(a.run("SessionStart", source="startup"))
    assert "Terminei:" not in ctx(a.run("SessionStart", source="clear"))
    a.env["LONGRUN_AVISOS"] = "1"
    assert "Terminei:" in ctx(a.run("SessionStart", source="startup"))
    a.env["CLAUDE_CODE_ENTRYPOINT"] = "cli"
    a.env["LONGRUN_AVISOS"] = "0"
    assert a.run("SessionStart", source="startup") == {}
    assert "Terminei:" not in json.dumps(a.run("UserPromptSubmit", prompt="oi"))


def test_modelo_dos_avisos_e_escolha_da_pessoa(tmp_path):
    """1.15.13: sem a variável vale o formato de blocos; "original" usa o arquivo guardado; nome errado cai no padrão."""
    a = Ambiente(tmp_path)
    a.env.update({"LONGRUN_AVISOS": "", "CLAUDE_CODE_ENTRYPOINT": "cli"})
    a.env.pop("LONGRUN_AVISOS_MODELO", None)
    novo = ctx(a.run("SessionStart", source="startup"))
    assert "P<n>: Sua resposta <n>:" in novo and "🔵" not in novo
    # 1.15.14: a linha diz o que fazer agora, e o começo dela não muda (é por ele que os leitores a reconhecem)
    assert "`⏸ PARO E ESPERO a resposta <n>: " in novo and "RESPONDA, estou esperando" in novo and "digite: <n> ok`" in novo
    assert "`▶ CONTINUO sem a resposta <n>: " in novo and "Responda só se quiser mudar`" in novo
    a.env["LONGRUN_AVISOS_MODELO"] = "original"
    original = ctx(a.run("SessionStart", source="startup"))
    assert "🔵 CONTINUO sem esta resposta" in original and "P<n>:" not in original
    for errado in ("nao-existe", "../README", ""):
        a.env["LONGRUN_AVISOS_MODELO"] = errado
        assert ctx(a.run("SessionStart", source="startup")) == novo, errado


def test_avisos_somam_ao_texto_do_clear(tmp_path):
    a = Ambiente(tmp_path)
    a.env.update({"LONGRUN_AVISOS": "", "CLAUDE_CODE_ENTRYPOINT": "cli"})
    h = a.proj / "handoffs" / "history" / "2026-11-01T000000Z-x.md"
    h.write_text("# x")
    c = ctx(a.run("SessionStart", source="clear"))
    assert "Sessão limpa" in c and "Terminei:" in c


def test_handoff_ao_passar_de_150_mil_e_a_cada_50_mil(tmp_path):
    """1.14.9 (Nei, 07/12/2026): handoff sempre que passar de 150 mil, mesmo abaixo da faixa 2.
    Desde a 1.14.11 só com LONGRUN_HANDOFF_TOKENS ligado."""
    a = Ambiente(tmp_path)
    a.env["LONGRUN_HANDOFF_TOKENS"] = "150000"
    a.linhas(assistente(140_000))
    assert a.run("PostToolUse") == {}
    a.linhas(assistente(160_000))
    texto = ctx(a.run("PostToolUse"))
    assert "Passou de 150 mil" in texto and "grave o handoff AGORA" in texto
    assert a.run("PostToolUse") == {}  # uma vez por marco
    a.linhas(assistente(205_000))
    assert "Passou de 200 mil" in ctx(a.run("PostToolUse"))
    a.linhas(assistente(60_000))  # compactou: o marco volta a valer
    assert a.run("PostToolUse") == {}
    a.linhas(assistente(151_000))
    assert "Passou de 150 mil" in ctx(a.run("PostToolUse"))


def test_handoff_150_mil_em_execucao_longa(tmp_path):
    a = Ambiente(tmp_path)
    lr = a.proj / "longrun" / "x"
    lr.mkdir(parents=True)
    (lr / "state.md").write_text("em andamento")
    a.env["LONGRUN_HANDOFF_TOKENS"] = "150000"
    a.linhas(assistente(170_000))
    texto = ctx(a.run("PostToolUse"))
    assert "Passou de 150 mil" in texto and "grave o handoff AGORA" in texto


def test_handoff_so_na_faixa_2_por_padrao(tmp_path):
    """1.14.11 (Nei, 15/12/2026): sem LONGRUN_HANDOFF_TOKENS, 150/200/250 mil não pedem handoff; só a faixa 2 (70%)."""
    a = Ambiente(tmp_path)
    for tok in (160_000, 205_000, 255_000, 520_000):  # até ~54% do ponto de compactação (~967 mil)
        a.linhas(assistente(tok))
        assert a.run("PostToolUse") == {}
        assert a.run("UserPromptSubmit") == {}
    a.linhas(assistente(700_000))  # ~72%: faixa 2
    assert "grave o handoff AGORA" in ctx(a.run("PostToolUse"))


def test_execucao_longa_sem_marco_por_padrao(tmp_path):
    a = Ambiente(tmp_path)
    lr = a.proj / "longrun" / "x"
    lr.mkdir(parents=True)
    (lr / "state.md").write_text("em andamento")
    a.linhas(assistente(170_000))
    assert a.run("PostToolUse") == {}


def test_janela_nativa_vem_do_retrato_da_barra(tmp_path, monkeypatch):
    """1.14.10: base da compactação = ctx_tokens*100/ctx_pct do retrato que a statusLine grava."""
    est = tmp_path / "estado"; est.mkdir()
    sid = "abcd1234-0000"
    monkeypatch.setenv("TERMINAIS_DIR", str(tmp_path))
    (est / f"{sid}.json").write_text(json.dumps({"ctx_pct": 49, "ctx_tokens": 195765, "em": time.time()}))
    assert hook.janela_nativa(sid) == 399520
    (est / f"{sid}.json").write_text(json.dumps({"ctx_pct": 49, "ctx_tokens": 195765, "em": time.time() - 3600}))
    assert hook.janela_nativa(sid) == 0          # retrato velho
    (est / f"{sid}.json").write_text(json.dumps({"ctx_pct": 3, "ctx_tokens": 30000, "em": time.time()}))
    assert hook.janela_nativa(sid) == 0          # pct pequeno demais
    assert hook.janela_nativa("../etc") == 0


def test_subiu_faixa_usa_janela_nativa(tmp_path, monkeypatch):
    monkeypatch.setattr(hook, "uso_contexto", lambda t: (200_000, 967_000))
    monkeypatch.setattr(hook, "janela_nativa", lambda sid: 400_000)
    monkeypatch.delenv("LONGRUN_TETO", raising=False)
    nivel, pct, tok, janela = hook.subiu_faixa({"session_id": "abcd1234-0000"}, {})
    assert (janela, round(pct), nivel) == (400_000, 50, 1)
    monkeypatch.setenv("LONGRUN_TETO", "300000")   # teto manual continua vencendo
    assert hook.subiu_faixa({"session_id": "abcd1234-0000"}, {})[3] == 967_000


def compactacao(**meta):
    return {"type": "system", "subtype": "compact_boundary", "timestamp": iso(time.time()), "compactMetadata": meta}


def test_usage_de_antes_da_compactacao_nao_conta(tmp_path):
    """1.14.12: 582 mil de antes da compactação viravam "83%" na volta, com ~107 mil reais (25/12/2026)."""
    a = Ambiente(tmp_path)
    a.linhas(assistente(900_000), compactacao(preTokens=900_000, postTokens=29_369))
    assert hook.uso_contexto(str(a.tr))[0] == 29_369
    assert "ponto de compactação" not in ctx(a.run("UserPromptSubmit", prompt="oi"))
    a.linhas(assistente(107_544))                # 1ª resposta depois: volta a valer o usage
    assert hook.uso_contexto(str(a.tr))[0] == 107_544


def test_compactacao_sem_post_tokens_vale_zero(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(900_000), compactacao(preTokens=900_000))
    assert hook.uso_contexto(str(a.tr))[0] == 0


def test_texto_que_cita_compact_boundary_nao_zera_a_medida(tmp_path):
    a = Ambiente(tmp_path)
    a.linhas(assistente(900_000), {"type": "user", "message": {"content": "subtype"}, "x": "compact_boundary"},
             {"type": "user", "message": {"content": [{"type": "tool_result", "content": '{"subtype": "compact_boundary"}'}]}})
    assert hook.uso_contexto(str(a.tr))[0] == 900_000


def test_reinicio_depois_da_ultima_resposta_avisa_na_tela(tmp_path):
    """1.14.13: a máquina ligou depois da última resposta → aviso na tela e ordem de conferir; senão, silêncio."""
    a = Ambiente(tmp_path)
    a.env.update({"LONGRUN_AVISOS": "", "CLAUDE_CODE_ENTRYPOINT": "cli"})
    a.linhas(assistente(10_000))
    agora = time.time()
    a.env["LONGRUN_LIGOU"] = str(agora + 60)
    r = a.run("SessionStart", source="resume")
    assert "reiniciou" in r["systemMessage"] and "REINICIOU" in ctx(r) and "Terminei:" in ctx(r)
    assert "systemMessage" not in a.run("SessionStart", source="startup")
    a.env["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
    assert "REINICIOU" not in json.dumps(a.run("SessionStart", source="resume"))
    a.env["CLAUDE_CODE_ENTRYPOINT"] = "cli"
    a.env["LONGRUN_LIGOU"] = str(agora - 7 * 86400)
    assert "REINICIOU" not in json.dumps(a.run("SessionStart", source="resume"))
