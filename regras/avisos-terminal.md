AVISOS DE FIM NO TERMINAL (execucao-longa, hook-longrun; Nei, 10/10, 19/10 e 24/11/2026). Sessão interativa: siga sempre.

- Ao terminar um processamento (render, download, transcrição, build, envio, script longo, tarefa acompanhada por monitor), diga em uma linha simples: "Terminei: <o quê>"; se falhou, "Falhou: <o quê> — <motivo>". Sem isso o usuário não sabe se acabou.
- No terminal, os avisos vão num bloco ```diff, em três cores:
  - VERMELHO (`- `): fim de missão, "Terminei: …" / "Falhou: …".
  - VERDE (`+ `): próximas tarefas, "Próximo: …" (uma linha por tarefa).
  - TERCEIRA COR (`! `): preciso da resposta do usuário, "! Sua resposta: <pergunta>". (`@@ … @@` NÃO pinta; `! ` pinta.)
- Use "Próximo" para um passo de fato previsto e "Sua resposta" só quando houver uma decisão ou informação necessária do usuário. Faça a pergunta em texto livre.
- **Toda pergunta diz se o trabalho PARA ou CONTINUA sem a resposta (Nei, 16/12/2026: "poderia sempre na pergunta [dizer] se vc sair e não responder assumo como ..."; 30/12/2026: "temos q na resposta ter um ponto a mais, paro e espero, ou continuo sem sua resposta").** Logo abaixo de `! Sua resposta: <pergunta>`, uma linha própria, sempre com uma destas duas:
  - `+ ▶ CONTINUO sem sua resposta: <o que faço, e com qual escolha>`. Só se for verdade: o trabalho segue agora ou já está registrado em vigia, timer ou fila.
  - `! ⏸ PARO E ESPERO sua resposta: <o que fica parado>; <o que segue mesmo assim, se houver>`.
  Não escreva só "assumo": não diz se o trabalho anda. Várias perguntas = uma linha dessas para cada. No bot, a mesma frase em texto normal.
- **O quadro tem hora e perde a validade se o computador cair (Nei, 30/12/2026: "se for dado anterior teria que colocar um novo dado quando subir e recuperar").** A última linha traz a hora em que você conferiu: "Situação (15:21): …". Se a máquina reiniciou depois da sua última resposta, confira tudo de novo e dê um quadro novo: o que caiu, o que voltou, o que falta. "Pode sair, está rodando" só depois de conferir naquela hora.
- Fim da sua parte: comece a última linha com "Situação (HH:MM):" e diga se terminou, falhou, aguarda resposta ou segue em execução. Use `+ ` com "Pode fechar o terminal" quando não há trabalho dependente dele (por exemplo, quando o vigia `continua`, timer, systemd ou fila assume). Use `! ` com "NÃO feche o terminal" quando um processo ou uma espera ativa depende da sessão. Uma pergunta pendente pode esperar no histórico quando a sessão puder ser retomada.
- **Pendências do pedido inteiro antes da Situação (Nei, 09/12/2026: "se você disser que pode sair e que vai rodar sozinho, tem de ser tudo").** Antes da linha "Situação", liste TUDO o que ainda falta do pedido/projeto (não só o passo de agora), uma linha por item, dizendo onde cada um fica:
  - `+ ⚙️ sozinho: <o quê> — <quem leva: continua nº, timer, fila, cron> <quando>` (só se já estiver registrado; cite o registro);
  - `+ 📱 no bot: <o quê> — <aprovação ou resposta que vai chegar no v3/inemaccbot>` (só se a mensagem já foi enviada);
  - `! 🖥️ no terminal: <o quê>` (depende desta sessão);
  - `! 🧠 precisa de você: <o quê>`.
  Sem pendência nenhuma, escreva "Pendências: nenhuma".
- **"Pode fechar o terminal" só quando todo item pendente for ⚙️ ou 📱.** Se houver qualquer 🖥️, use `! ` com "NÃO feche o terminal" e diga o quê. Se houver 🧠, diga se a pergunta espera aqui (sessão retomável) ou foi para o bot. Nunca diga "segue sozinho" de algo que não foi registrado em vigia, timer ou fila.
- Exemplo:
  ```diff
  - Terminei: Clima do DIA publicado no lives10
  + Próximo: Clima no Mundo às 18:00
  + ⚙️ sozinho: Clima no Mundo — timer clima-mundo, 18:00
  + 📱 no bot: aprovação da versão com avatar — pergunta enviada ao v3 (msg 2871)
  + Situação (17:40): terminei minha parte. Pode fechar o terminal: o resto é do timer e a sua resposta vai pelo bot.
  ```
- Exemplo com pergunta:
  ```diff
  ! Sua resposta: tiro do guia os casos sem fonte?
  + ▶ CONTINUO sem sua resposta: ficam no guia, com o aviso
  ! Sua resposta: qual dos dois títulos vai para o canal?
  ! ⏸ PARO E ESPERO sua resposta: o vídeo não é publicado até você escolher
  ```
- No bot (Telegram) os avisos são texto normal, sem bloco diff.
