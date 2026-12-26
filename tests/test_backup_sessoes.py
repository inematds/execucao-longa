import os, pathlib, sqlite3, subprocess, tarfile

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "tools" / "backup-sessoes.sh"


def rodar(home, destino, *args):
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "DESTINO": str(destino), "PERMITE_MESMO_DISCO": "1"}
    return subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, check=True)


def escrever(base, caminho, texto):
    f = base / caminho
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(texto)
    return f


def test_backup_e_restauracao(tmp_path):
    home, destino, volta = tmp_path / "home", tmp_path / "destino", tmp_path / "volta"
    sessao = escrever(home, ".claude/projects/p/a.jsonl", '{"a":1}\n')
    escrever(home, ".codex/sessions/2026/b.jsonl", '{"b":2}\n')
    escrever(home, ".claude/CLAUDE.md", "regras")
    escrever(home, ".claude/skills/s/.env", "CHAVE=x")
    escrever(home, ".claude/skills/s/SKILL.md", "skill")
    escrever(home, ".codex/auth.json", "{}")
    db = sqlite3.connect(home / ".codex/memories_1.sqlite")
    db.execute("create table t(x)"); db.execute("insert into t values (7)"); db.commit(); db.close()

    rodar(home, destino)
    sessao.unlink()                      # apagada na origem: tem que continuar no espelho
    rodar(home, destino)

    assert (destino / "espelho/claude/projects/p/a.jsonl").read_text() == '{"a":1}\n'
    foto = next((destino / "fotos").iterdir())
    nomes = tarfile.open(foto / "config.tar.gz").getnames()
    assert ".claude/CLAUDE.md" in nomes and ".claude/skills/s/SKILL.md" in nomes
    assert not [n for n in nomes if n.endswith((".env", "auth.json"))]
    assert sqlite3.connect(foto / "memories_1.sqlite").execute("select x from t").fetchone() == (7,)
    assert (destino.stat().st_mode & 0o777) == 0o700

    rodar(home, destino, "restaurar", str(volta))
    assert (volta / ".claude/projects/p/a.jsonl").read_text() == '{"a":1}\n'
    assert (volta / ".codex/sessions/2026/b.jsonl").read_text() == '{"b":2}\n'
    assert (volta / ".claude/CLAUDE.md").read_text() == "regras"
    assert (volta / ".claude/skills/s/SKILL.md").read_text() == "skill"
    assert sqlite3.connect(volta / ".codex/memories_1.sqlite").execute("select x from t").fetchone() == (7,)


def test_arquivo_truncado_guarda_versao_e_link_de_pasta_e_copiado(tmp_path):
    home, destino, fora = tmp_path / "home", tmp_path / "destino", tmp_path / "fora"
    escrever(fora, "p/a.jsonl", "conteudo bom\n")
    (home / ".claude").mkdir(parents=True)
    (home / ".claude/projects").symlink_to(fora)
    rodar(home, destino)
    (fora / "p/a.jsonl").write_text("")
    rodar(home, destino)
    guardado = next((destino / "versoes").iterdir()) / "claude/projects/p/a.jsonl"
    assert guardado.read_text() == "conteudo bom\n"


def test_mesmo_disco_sem_liberar_falha(tmp_path):
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "DESTINO": str(tmp_path / "d")}
    r = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)
    assert r.returncode == 1 and not (tmp_path / "d").exists()


def test_arquivo_morto_versionado_e_pasta_com_credentials_no_nome_copiada(tmp_path):
    home, destino = tmp_path / "home", tmp_path / "destino"
    gz = escrever(home, ".local/share/execucao-longa/arquivo/claude/a.jsonl.gz", "conteudo bom")
    escrever(home, ".claude/projects/-home-credentials-app/b.jsonl", "ok")
    rodar(home, destino)
    gz.write_text("")
    rodar(home, destino)
    guardado = next((destino / "versoes").iterdir()) / "arquivo/claude/a.jsonl.gz"
    assert guardado.read_text() == "conteudo bom"
    assert (destino / "espelho/claude/projects/-home-credentials-app/b.jsonl").read_text() == "ok"


def test_duas_reducoes_no_mesmo_dia_guardam_as_duas(tmp_path):
    home, destino = tmp_path / "home", tmp_path / "destino"
    for texto in ("versao um longa", "x", "versao tres ainda mais longa", "y"):
        escrever(home, ".claude/projects/p/a.jsonl", texto)
        rodar(home, destino)
    guardados = {f.read_text() for f in (destino / "versoes").rglob("a.jsonl*")}
    assert guardados == {"versao um longa", "versao tres ainda mais longa"}


def test_historico_sqlite_tem_uma_copia_so_e_volta_na_restauracao(tmp_path):
    home, destino, volta = tmp_path / "home", tmp_path / "destino", tmp_path / "volta"
    escrever(home, ".claude/projects/p/a.jsonl", "x")
    escrever(home, ".claude/CLAUDE.md", "regras")
    (home / ".codex").mkdir()
    db = sqlite3.connect(home / ".codex/thread_history_1.sqlite")
    db.execute("create table t(x)"); db.commit(); db.close()
    rodar(home, destino)
    assert (destino / "espelho/codex/thread_history_1.sqlite").exists()
    assert not list((destino / "fotos").rglob("thread_history*"))
    rodar(home, destino, "restaurar", str(volta))
    assert (volta / ".codex/thread_history_1.sqlite").exists()
