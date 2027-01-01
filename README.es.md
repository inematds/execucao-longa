# Ejecución Larga

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

[![Ejecución Larga](guia/assets/banner-es.jpg)](https://inematds.github.io/execucao-longa/guia/es/)

Kit para mantener a un agente (Codex `/goal` o Claude Code `/goal`) trabajando durante horas **sin perder el rumbo**: objetivo con prueba de listo, estado en archivos y reglas de parada.

📖 Guía visual: **https://inematds.github.io/execucao-longa/guia/es/**

🎬 Video: https://www.youtube.com/watch?v=Jv9QHUQQi0Q

## En 5 pasos

**1. Crea la carpeta de la ejecución en tu proyecto**
```bash
~/projetos/execucao-longa/tools/novo-longrun.sh ~/projetos/mi-proyecto mi-objetivo
# → mi-proyecto/longrun/2026-10-01-mi-objetivo/ con goal, plan, state, progress, failures, decisions y canal (notas de lo que la compactación pierde)
```

Qué guarda cada archivo de la carpeta:

| archivo | para qué sirve | cómo se escribe |
|---|---|---|
| `goal.md` | el objetivo, el criterio de terminado (`comando → salida esperada`), los topes de tiempo, tokens y memoria, y lo que el humano aprueba | se escribe al inicio |
| `plan.md` | la estrategia actual y los próximos pasos | se reescribe cuando cambia |
| `state.md` | lo que funciona, lo que falta y los comandos para retomar; "concluido" aquí cierra la ejecución | se reescribe, con fecha y hora |
| `progress.md` | una línea por checkpoint: commit, criterio alcanzado, tokens, compactaciones | solo se agrega |
| `failures.md` | lo que se rompió, lo que se intentó, el resultado y si fue prompt o infra | solo se agrega; al final, la corrección mínima se convierte en una línea en el `FALHAS.md` del proyecto |
| `decisions.md` | cada decisión, el motivo y la alternativa descartada | solo se agrega |
| `canal.md` | lo que la compactación hace olvidar al agente: hechos, aprendizajes, glosario, trampas | solo se agrega, temprano (el hook avisa en ~50% del contexto) |

Después de que la sesión termina, el vigía `continua` lee solo el `CONTINUAR.md` de la producción y no toca esta carpeta: quien cierra la ejecución actualiza `state.md` y `progress.md`.

**2. Completa el `goal.md`** — el resultado en una frase + criterios con el formato `comando → salida esperada`, cubriendo:
- **función** (hace lo que debía) · **regresión** (no rompió el resto) · **límite** (no tocó lo que no debía)
- mínimo **nivel 3**: no se puede cumplir con un atajo (ej.: "0 fallos **y** ≥ 48 tests **y** `tests/` intacto", no solo "0 fallos")

**3. Inicia el goal**
- Codex: `codex` → pega `templates/prompt-goal-codex.md` completado en `/goal`
- Claude Code: `/goal` con `templates/prompt-goal-claude.md` — la prueba tiene que **aparecer en la salida** (el evaluador solo lee la conversación)

**4. Sigue sin interrumpir** — `/goals`, `/goal pause|resume`, `/side` (Codex). Detente e interviene si:
- 3 ciclos sin avance medible;
- el agente repite "voy a terminar y hacer commit" sin terminar, o reabre ítems ya hechos (el contexto se degradó);
- 3.ª compactación en la misma sesión → handoff + sesión nueva.

**5. Cierra y mide** — `state.md` dice "concluido", corres el test final por tu cuenta, y:
```bash
python3 ~/projetos/execucao-longa/tools/medir-sessao.py <sesión.jsonl>             # duración, compactaciones, tokens, caché
python3 ~/projetos/execucao-longa/tools/medir-sessao.py <sesión.jsonl> --json --por-turno
```

**¿Prefieres que corra solo?** En lugar del paso 3, pon `prompt.md` + `loop.env` en la carpeta (copia de [`longrun/2026-10-01-medir-sessao/`](longrun/2026-10-01-medir-sessao/)) y corre `tools/loop-longrun.sh <carpeta>`. Cada ciclo es un `codex exec` con tope; el test decide si sigue, y el loop se detiene solo (concluido, estancamiento o tope).

## Instalar una vez por máquina

1. Clona en `~/projetos/execucao-longa`.
2. Pega [`templates/AGENTS-long-run.md`](templates/AGENTS-long-run.md) en el `CLAUDE.md` y el `AGENTS.md` globales — el agente sigue el método sin que se lo recuerden.
3. Instala las skills `session-handoff` y `prime` de **[skillmanager3x](https://inematds.github.io/skillmanager3x/guia/es/)** ([repo](https://github.com/inematds/skillmanager3x); misma versión del kit [agente-claude-codex](https://github.com/inematds/agente-claude-codex) 1.5.2): `cp -r skill/pt/session-handoff skill/pt/prime ~/.claude/skills/`. El hook solo **pide** el handoff; quienes lo graban (`handoff-grava.py`, `latest.md` como índice de abiertos) y lo retoman (`/prime`) son esas skills. Desde la 1.5.2 el handoff se verifica: el script graba el commit y el sha256 de los archivos (`handoff-grava.py --conferir` detecta un handoff viejo), cada `[confirmed]` apunta a un commit, prueba o archivo, y 5 preguntas de prueba permiten que `/prime` muestre cuánto recuperó (N/5).
4. En `~/.claude/settings.json`, conecta `tools/hook-longrun.sh` a `PreCompact`, `SessionStart` (matcher `startup|compact|resume|clear`), `PostToolUse`, `UserPromptSubmit` y `Stop`. Avisa al agente por **franja de contexto**, medida sobre el **punto en que Claude Code compacta** (~967 mil en los modelos de 1M, según la documentación de Claude Code; `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, `LONGRUN_TETO` o, desde la 1.11.7, el `autoCompactWindow` de las settings (nivel superior o `modelSettings.<modelo>`) lo cambian. **Consejo (22/11/2026): pon `"autoCompactWindow": 400000`** (o `/autocompact 400k`): el modelo recuerda peor con el contexto lleno ("context rot", guía de ingeniería de contexto de Anthropic), y en metas de horas compactar en 400 mil rinde más que esperar los ~967 mil; el costo es compactar más veces, por eso el handoff en las franjas importa aún más. Con 400 mil, las franjas caen en ~200/280/340 mil. Las compactaciones de 200–575 mil vistas en los registros eran por **inactividad**, ~55 min sin actividad, no por tamaño): ~50% → anotar en `canal.md`; ~70% → actualizar el estado y `/compact`; ~85% → `/session-handoff` + sesión nueva + `/prime`. También pide releer el estado tras compactar o retomar. En cualquier sesión pide el handoff en ~70%/~85% y tras compactar, **comprueba** en la transcripción que se grabó un archivo en `handoffs/history/` (insiste hasta 2 veces y avisa "handoff verificado" o "NO se grabó"), pide sesión nueva en la 3.ª compactación y, tras más de 60 min parado con contexto de más de 150 mil, **bloquea una vez** el mensaje para avisar que el caché venció (reenviar continúa; `/clear` empieza limpio y la sesión nueva señala el último handoff). Y pon `"cleanupPeriodDays": 365` (el valor por defecto de 30 días borra las transcripciones). **Handoff por inactividad (1.5.1, evento `Stop`):** al terminar cada respuesta, con contexto ≥ 200 mil tokens y la carpeta `handoffs/`, el hook solo **programa** (timer `systemd-run --user`, uno por sesión, rehecho en cada respuesta) una revisión para dentro de 45 min (desde la 1.9.6; eran 30, y la compactación por inactividad llega hacia los 54 min). Si la sesión sigue parada, sin handoff reciente y con la caché de 1 h vigente (< 55 min), graba el handoff en una **copia** de la sesión (`claude -p --resume --fork-session`, mismo modelo, caché caliente) que solo puede ejecutar `handoff-grava.py` y leer archivos; registro en `~/.local/state/execucao-longa/ocioso.log`, y el aviso de caché vencida menciona el handoff grabado. Ya no se interrumpe a quien está trabajando: el pedido "Handoff continuo" de la 1.1–1.4 (cada 30 min de trabajo) queda apagado (`LONGRUN_CONTINUO_TOKENS=200000` lo vuelve a encender). **Desde la 1.8.6** el resumen de ausencia que Claude Code graba cuando cambias de foco (`away_summary`) y los comandos locales como `/exit` ya no cuentan como "la sesión avanzó", y solo vale como handoff reciente el grabado hasta 5 min antes de la última respuesta (antes, un handoff de 30 min atrás dejaba fuera el final del trabajo). Ajustes: `LONGRUN_OCIOSO_MIN`, `LONGRUN_OCIOSO_TOKENS` (0 lo apaga), `LONGRUN_CACHE_MIN`. **Desde la 1.12.7**, un proyecto sin la carpeta `handoffs/` ya no se queda sin handoff: la copia graba en el hub central `~/projetos/wifi/handoffs` (`LONGRUN_HANDOFF_CENTRAL`), con `--repo` de los repositorios tocados. Además, en el reenvío después del bloqueo de la pausa, el agente se entera del bloqueo (antes el aviso solo le aparecía al usuario), lo dice en una línea y, si la sesión no tiene handoff, lo graba antes de continuar. **Medición de retomada (1.6.1):** si el handoff más reciente del proyecto tiene la sección "Perguntas-teste" (preguntas de prueba; kit agente-claude-codex 1.5.2+), después de compactar, de `--resume` y al reenviar tras una pausa con caché vencida, el hook pide al agente las 5 respuestas **de memoria, antes de abrir el handoff**; los envía a `tools/nota-retomada.py`, que **les da la nota según las claves de las preguntas** (1.10.6; antes el propio agente se calificaba), guarda las respuestas para auditar y separa el error por handoff desactualizado (la fuente cambió) de la información perdida en la reanudación. En la sesión limpia pide la nota del `/prime`. `python3 tools/nota-retomada.py --relatorio` muestra el acierto y el contexto por modo (compactada, retomada, continuada, prime); `LONGRUN_MEDIR=0` lo apaga. **Índice de abiertos (1.2.0):** con el `latest.md` en formato índice (grabado por el `handoff-grava.py` de la skill session-handoff, kit agente-claude-codex 1.4.1+, distribuida también por skillmanager3x), la sesión limpia lista todos los trabajos abiertos del proyecto, no solo el último, y avisa los snapshots cuyo sello en el nombre es posterior a la grabación (sello inventado).
4b. **Avisos de fin en la terminal (1.13.7, opcional):** en toda sesión interactiva (startup, clear, compact, resume) el hook inyecta la regla del modelo elegido (por defecto, [`regras/avisos-terminal.md`](regras/avisos-terminal.md)): lo que terminó o falló, las preguntas numeradas (cada una dice si el trabajo se detiene o continúa sin la respuesta), los próximos pasos, los pendientes y si se puede cerrar la terminal (solo cuando nada requiere tu atención). **Son dos modelos, y cada persona elige el suyo (1.15.13):** el **de bloques**, predeterminado, y el **original**, guardado en [`regras/avisos-terminal-original.md`](regras/avisos-terminal-original.md). En el modelo de bloques, desde la 1.15.14, cada pregunta también dice qué hacer ahora: responder, porque el trabajo está esperando, con la opción predeterminada que aceptas escribiendo `1 ok`, o responder solo si quieres cambiarla. Los ejemplos y la variable están justo abajo, en [Los dos modelos de aviso](#los-dos-modelos-de-aviso). Si la computadora se reinició después de la última respuesta, la sesión retomada avisa en pantalla que el cuadro es de antes de la caída y pide revisar todo de nuevo (1.14.13). En `claude -p` (entrypoint `sdk*`) y en la copia headless quedan desactivados. `LONGRUN_AVISOS=0` los desactiva, `LONGRUN_AVISOS=1` los fuerza. Para cambiar el texto, edita el archivo de reglas; el `CLAUDE.md` global solo apunta hacia aquí.
5. Vigía: copia `tools/systemd/longrun-vigia.*` a `~/.config/systemd/user/` y corre `systemctl --user enable --now longrun-vigia.timer` (avisa ejecuciones detenidas u ociosas).
6. Crons que llaman agentes: `flock -n <lock> timeout <tope> <script>`.

**Espera larga → vigilante `continua`.** Para trabajos que tardan horas (avatar, render, generador externo), la sesión deja una nota `<pasta>/CONTINUAR.md`, la registra en el vigilante y puede cerrarse; cuando está listo, una sesión nueva lee la nota y termina. El vigilante en uso está en `~/projetos/wifi/continua` (privado); el kit público, con guía y copia del vigilante, es [espera-sem-voce](https://inematds.github.io/espera-sem-voce/guia/). El `longrun-vigia` del paso 5 es otra cosa: solo avisa de una ejecución larga detenida.

### Los dos modelos de aviso

El mismo final de tarea en los dos modelos. En cualquiera de ellos, respondes con el número ("1 el segundo título"). La [guía](https://inematds.github.io/execucao-longa/guia/es/#modelos-aviso) muestra los dos con los colores de la terminal.

Los ejemplos están en portugués porque así está escrito el texto de la regla: "Terminei" = terminé, "Falhou" = falló, "Sua resposta" = tu respuesta, "PARO E ESPERO" = me detengo y espero, "Responda, estou esperando" = responde, estoy esperando, "para aceitar o padrão, digite: 1 ok" = para aceptar la opción predeterminada, escribe: 1 ok, "CONTINUO" = continúo, "Responda só se quiser mudar" = responde solo si quieres cambiarlo, "Próximo" = siguiente, "sozinho" = corre solo, "precisa de você" = te necesita, "NÃO feche" = no cierres.

**En bloques (el predeterminado, desde el 01/01/2027).** Orden: Terminei, preguntas, lista de acciones, 🧠 y Situação. Rojo solo para "Terminei" y "Falhou"; la marca `P1:` en amarillo mostaza; el destino de la pregunta y la línea 🧠 en azul.

````markdown
```diff
- Terminei: guia dos casos
```
```bat
P1: Sua resposta 1: qual dos dois títulos vai para o canal?
```
`⏸ PARO E ESPERO a resposta 1: o vídeo não é publicado. RESPONDA, estou esperando. Para aceitar o padrão (publicar com o primeiro), digite: 1 ok`

```bat
P2: Sua resposta 2: tiro do guia os casos sem fonte?
```
`▶ CONTINUO sem a resposta 2: ficam no guia, com o aviso. Responda só se quiser mudar`

```diff
+ Próximo: com a resposta 1, publicar o vídeo
+ ⚙️ sozinho: tradução EN/ES — continua nº 412, 18:00
```
`🧠 precisa de você: resposta 1`
```diff
! Situação (17:40): NÃO feche o terminal, falta a resposta 1
```
````

**Original (compacto).** Las preguntas primero, cada una en una sola línea; un bloque único cierra la respuesta, con lo que depende de ti en rojo. Es la copia fiel de la regla que se aplicaba antes, guardada en `regras/avisos-terminal-original.md`.

````markdown
**1 · Título do vídeo** — **🛑 PARO E ESPERO esta resposta: o vídeo não é publicado** — qual dos dois títulos vai para o canal?

**2 · Casos sem fonte** — `🔵 CONTINUO sem esta resposta: ficam no guia, com o aviso` — tiro do guia?

```diff
- Terminei: guia dos casos
+ Próximo: com a resposta 1, publicar o vídeo
+ ⚙️ sozinho: tradução EN/ES — continua nº 412, 18:00
- 🧠 precisa de você: escolher o título (pergunta 1)
- Situação (17:40): NÃO feche o terminal, falta a sua resposta da pergunta 1.
```
````

**Cómo elegir.** Sin la variable, se aplica el modelo en bloques. Para el original, agrega la clave en el bloque `env` de `~/.claude/settings.json`. Si el bloque ya existe, pon solo la clave dentro de él, sin crear otro; si no existe, créalo así:

```json
"env": { "LONGRUN_AVISOS_MODELO": "original" }
```

Para volver atrás, borra solo esa clave. Se aplica en las conversaciones abiertas o retomadas después del cambio. Para un modelo propio, copia uno de los archivos como `regras/avisos-terminal-meu.md` y usa `meu`; un nombre que no existe recurre al predeterminado.

## "Sessão parada há Xh: o cache venceu" (sesión detenida, caché vencido) no es un error

Al volver a una sesión detenida hace más de 60 min con más de 150 mil tokens de contexto, el hook (`UserPromptSubmit`, función `pausa` en `tools/hook-longrun.py`) **retiene el primer mensaje una vez**. El caché del prompt dura ~1 h; después, el siguiente mensaje relee toda la conversación sin caché y gasta mucho del límite. El aviso te deja elegir antes de pagar.

Ejemplo real (sesión detenida hace 5h33 con 220 mil tokens; el aviso del hook está en portugués):

```
● UserPromptSubmit operation blocked by hook:
  Sessão parada há 5h33: o cache venceu e esta mensagem vai reprocessar ~220 mil tokens do seu limite.
  Para continuar aqui, reenvie a mensagem. Para começar limpo: /clear e depois /prime
  (o último handoff do projeto é indicado na abertura).

  Original prompt: ficou muito ruim, a movimentação da apresentação...
```

Qué hacer:

- **Seguir en esta sesión:** reenvía el mismo mensaje. Pasa directo (la retención vale una vez por pausa y queda guardada en el estado de la sesión).
- **Empezar liviano (recomendado):** `/clear` y luego `/prime`. La sesión nueva lee el último handoff y repites el pedido con ~20 mil tokens en lugar de 220 mil.

Cada sesión cuenta aparte: dos sesiones detenidas muestran el aviso una vez cada una. Ajuste por variable de entorno:

| Variable | Por defecto | Efecto |
|---|---|---|
| `LONGRUN_PAUSA_MIN` | `60` | minutos detenido antes de retener (ej.: `120`) |
| `LONGRUN_PAUSA_TOKENS` | `150000` | contexto mínimo para retener; `0` lo desactiva |

## Caché, handoff automático y compactación: cómo funciona

**Cuánto cuesta volver a una sesión detenida.** En cada mensaje, Claude Code reenvía la conversación entera. Con la caché caliente (hasta ~1 h desde la última respuesta), esa relectura sale por ~10% del precio normal de entrada. Pasada 1 h la caché vence: el siguiente mensaje reprocesa todo y vuelve a grabar la caché (~2× el precio normal, unas 20× un mensaje con caché caliente). En una sesión al 48% del contexto, son ~480 mil tokens releídos de una vez. En la suscripción esto no es dinero, pero sale de la cuota de uso (límite de 5 h y semanal). Se paga una sola vez: los mensajes siguientes vuelven a ser baratos.

**Por eso el handoff tiene su momento.** Grabado con la caché caliente, el handoff cuesta un mensaje barato. Pedido después de que la caché venció, paga él mismo la relectura completa. `/compact` cuesta lo mismo, porque también lee todo. Si el trabajo ya está en archivos (commits, pendientes, CLAUDE.md), se puede hacer `/clear` + `/prime` sin handoff, y sale barato, porque el prime lee solo lo necesario. Solo vale pagar la relectura cuando hay decisiones que quedaron únicamente en la conversación.

**Handoff automático por inactividad.** El agente solo se ejecuta cuando llega un mensaje, y los hooks se disparan por evento, no por reloj: sin ayuda, nada graba el handoff mientras estás en otra cosa. `tools/hook-longrun.py` lo resuelve en el evento `Stop`:

1. Al final de cada respuesta, con contexto ≥ 200 mil tokens (~20% de la ventana de 1M) y la carpeta `handoffs/` en el proyecto, programa un temporizador (`systemd-run --user`, uno por sesión, rehecho en cada respuesta) para dentro de 45 min.
2. Cuando el temporizador se dispara, el hook revisa tres cosas: la sesión sigue detenida, no hay handoff de esta sesión grabado hasta 5 min antes de la última respuesta, y la caché todavía vale (< 55 min).
3. Si se cumplen las tres, graba el handoff en una **copia** de la sesión (`claude -p --resume --fork-session`, mismo modelo, por la suscripción). La copia lee con la caché caliente y solo puede ejecutar `handoff-grava.py` y leer archivos. La sesión abierta no se toca.
4. Cada revisión queda registrada en `~/.local/state/execucao-longa/ocioso.log` (grabó, o por qué no grabó).

**Línea de tiempo de una sesión detenida:**

| Tiempo detenida | Qué pasa |
|---|---|
| 0 | la respuesta termina y se programa el temporizador de 45 min |
| 3–12 min | si cambiaste de foco, Claude Code graba un "resumen de ausencia" (`away_summary`) en la conversación; eso **no** cuenta como actividad |
| 45 min | handoff grabado en la copia, con la caché caliente |
| ~54 min | Claude Code compacta solo por inactividad (solo por encima de ~200 mil tokens), aún con la caché caliente |
| 60 min | la caché vence |
| al volver | si compactó: la conversación sigue desde el resumen, barata, y el hook pide releer el handoff junto. Si no compactó y pasaron más de 60 min: el hook retiene el primer mensaje una vez (sección anterior) y muestra `/clear` + `/prime <handoff de esta sesión>` |

**Por qué 45 min y no 50.** La compactación por inactividad llega entre los 53 y 58 min, y la copia tarda 30–60 s más el arranque de Claude. A los 50 min podría llegar después del resumen o pasar el límite de 55 min de la caché. El costo es el mismo en cualquier momento antes de 1 h (una lectura con la caché caliente); 45 deja margen.

**La compactación automática no reemplaza al handoff.** El resumen pierde detalle (decisiones, archivos, lo que no hay que hacer), y no siempre ocurre. El 18/10/2026, una sesión detenida con 480 mil tokens no se compactó, y al volver se pagó la relectura completa. El handoff a los 45 min es la protección; la compactación es un extra cuando llega.

**Lo que hizo fallar el handoff automático** (corregido en la 1.8.5 y la 1.8.6):

- **Fecha del archivo.** Claude Code agrega líneas sin marca de tiempo después de la respuesta, y el hook lo leía como "la sesión avanzó". Ahora decide por la última línea con marca de tiempo.
- **Cambio de foco y `/exit`.** El `away_summary` y los comandos locales tienen marca de tiempo y también parecían actividad: 7 sesiones del 16/10 quedaron sin handoff. Ahora solo cuentan los mensajes del usuario y las respuestas del agente.
- **Handoff viejo contando como reciente.** Un handoff de las 07:38 cubría una respuesta de las 08:06, y la última media hora se perdía. Ahora solo vale el handoff grabado hasta 5 min antes de la última respuesta. Si la caché vence con un handoff automático anterior al último trabajo, el aviso lo dice, en lugar de "ningún handoff".

| Variable | Predeterminado | Efecto |
|---|---|---|
| `LONGRUN_OCIOSO_MIN` | `45` | minutos detenida antes de grabar (no pases de ~45) |
| `LONGRUN_OCIOSO_TOKENS` | `200000` | contexto mínimo para grabar; `0` lo apaga |
| `LONGRUN_CACHE_MIN` | `55` | después de esto la copia no se ejecuta (la caché estaría fría) |

## Úsalo cuando / no lo uses cuando

| ✅ Úsalo | ❌ No lo uses (o divide en sesiones más cortas) |
|---|---|
| Un objetivo, comprobable con un comando | El objetivo cambia a mitad de camino |
| Trabajo local y reversible | Pasos pagos/irreversibles en el camino (pasan a ser puertas humanas) |
| Se puede medir el avance en cada ciclo | No hay forma de verificar más allá de "parece bien" |

¿Muchas tareas pequeñas y un backlog que crece? Usa el **modo cola** (plan §5.4).

## Copia de seguridad de las sesiones en otro disco

`tools/backup-sessoes.sh` copia sesiones, memorias, reglas y skills de Claude Code y de Codex. El espejo nunca borra; la configuración se convierte en un paquete por día. Los chats de claude.ai no se incluyen.

Cuidados: solo se excluyen los archivos de credenciales más comunes (`.env`, `auth.json`, `token.json`, `credentials.json`); las claves dentro de configuraciones, conversaciones o del historial de archivos siguen en la copia. Cuando un archivo se reduce en el origen, la versión anterior queda en `versoes/`. Solo lee `~/.claude` y `~/.codex`. Pon `MONTAGEM=/mnt/outro-disco` en el archivo de configuración para no escribir con el disco desmontado.

```bash
mkdir -p ~/.config && printf 'DESTINO=/mnt/outro-disco/sessoes\nMONTAGEM=/mnt/outro-disco\n' > ~/.config/backup-sessoes.conf
tools/backup-sessoes.sh                              # primera copia (puede tardar horas)
tools/backup-sessoes.sh restaurar ~/teste-de-volta   # probar la restauración
cp tools/systemd/backup-sessoes.* ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now backup-sessoes.timer   # todos los días a las 03:30
```

## Qué hay aquí

| | |
|---|---|
| [`tools/novo-longrun.sh`](tools/novo-longrun.sh) | Crea la carpeta `longrun/` de una ejecución a partir de las plantillas |
| [`tools/loop-longrun.sh`](tools/loop-longrun.sh) | Loop headless: ciclos de `codex exec` con flock, timeout y tope de memoria; el test decide; se detiene por estancamiento |
| [`tools/medir-sessao.py`](tools/medir-sessao.py) | Mide una sesión (Codex o Claude): duración, compactaciones, tokens, caché, salida de herramientas, curva por turno |
| [`tools/hook-longrun.sh`](tools/hook-longrun.sh) | Hook de Claude Code: franjas de contexto (50/70/85% del punto de compactación), handoff verificado, aviso de caché vencido, guardar antes de compactar y releer después |
| [`tools/vigia.py`](tools/vigia.py) | Vigía (timer cada 10 min): avisa ejecuciones detenidas, detenidas sin aviso u ociosas |
| [`tools/arquivar-sessoes.py`](tools/arquivar-sessoes.py) | Higiene: informe del espacio de las sesiones antiguas; `--aplicar` comprime, `--restaurar` devuelve |
| [`tools/recall.py`](tools/recall.py) | Comando `recall`: busca en todo lo dicho con Codex y Claude (índice SQLite FTS5, reindexado cada hora) |
| [`tools/faxina-claude-mem.py`](tools/faxina-claude-mem.py) | Limpieza de claude-mem con respaldo: cola antigua, sesiones trabadas, logs |
| [`templates/`](templates/) | `goal.md` (con la escala de criterios), `state/plan/progress/failures/decisions.md`, prompts `/goal` y el fragmento LONG-RUN para `AGENTS.md`/`CLAUDE.md` |
| [`longrun/2026-10-01-medir-sessao/`](longrun/2026-10-01-medir-sessao/) | Ejemplo real: el piloto que construyó `medir-sessao.py` en 1 ciclo |
| [Plan](docs/PLANO-EXECUCAO-LONGA.md) | El método completo: criterios (§3.1), archivos de estado, recetas, modo cola, guardrails, fases y lecciones del piloto (en portugués) |
| [F7 retrospectiva](docs/experimento-f7-retrospectivo-2026-10.md) | Curva de caché y costo por turno en 3 sesiones reales + protocolo del experimento (en portugués) |
| [Investigación jul–oct/2026](docs/pesquisa-web-2026-10.md) | Qué cambió en Codex, Claude Code y otros, con fuentes (en portugués) |
| [Investigación: `/goal`, contexto y cola](docs/pesquisa-goal-contexto-fila-2026-10.md) | Deterioro de contexto, caché entre ciclos, modo cola (Symphony/Linear) (en portugués) |
| [Investigación: memoria, claude-mem y base de datos](docs/pesquisa-memoria-claude-mem-2026-10.md) | ¿Funciona claude-mem? ¿Sirve para los proyectos? Índice SQLite FTS5 sugerido (recall) — propuesta F8/F9 (en portugués) |
| [`docs/origem/`](docs/origem/) | Material que originó el proyecto |

Estado: F0–F5 hechas; F6 lista (no aplicada); F7 con curva retrospectiva, experimento prospectivo pendiente. F8 (recall) y F9 (limpieza de claude-mem) hechas. Detalles en el §8 del plan.
