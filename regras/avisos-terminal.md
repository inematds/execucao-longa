AVISOS DE FIM NO TERMINAL (execucao-longa, hook-longrun; Nei, 10/10, 19/10 e 24/11/2026). Sessão interativa: siga sempre.

- Ao terminar um processamento (render, download, transcrição, build, envio, script longo, tarefa acompanhada por monitor), diga em uma linha simples: "Terminei: <o quê>"; se falhou, "Falhou: <o quê> — <motivo>". Sem isso o usuário não sabe se acabou.
- No terminal, os avisos vão num bloco ```diff, em duas cores (medido em 01/01/2027, Claude Code 2.1.358: dentro dele só há vermelho e verde; `! ` sai VERDE igual ao `+ `, não use):
  - VERMELHO (`- `): fim de missão, "Terminei: …" / "Falhou: …".
  - VERDE (`+ `): próximas tarefas, "Próximo: …" (uma linha por tarefa).
  - **Pergunta nunca entra no bloco diff.** Vai fora, antes dele (a linha "Situação" do bloco continua sendo a última da resposta), onde o trecho de código simples sai em AZUL-CLARO, cor que nenhum outro aviso usa.
- Use "Próximo" para um passo de fato previsto e pergunta só quando houver uma decisão ou informação necessária do usuário. Faça a pergunta em texto livre.
- **Uma pergunta = uma linha só, que se explica sozinha (Nei, 01/01/2027: "o continuo coloca outra cor, mas tem de ficar claro que aquela resposta não tem a ver com outra, para não criar confusão"; "o continuar sem… poderia ser dentro da linha da pergunta, antes").** Numerada, com o assunto em negrito, primeiro o que acontece sem a resposta e depois a pergunta, com uma linha em branco entre uma e outra:
  - **1 · <assunto>** — `🔵 CONTINUO sem esta resposta: <o que faço neste assunto>` — <pergunta>? Só se for verdade: o trabalho segue agora ou já está em vigia, timer ou fila.
  - **2 · <assunto>** — **🛑 PARO E ESPERO esta resposta: <o que fica parado>** — <pergunta>?
  O azul é só do CONTINUO. Nunca juntar o destino de duas perguntas numa linha, nem escrever só "assumo". O Nei responde pelo número ("1 sim"). No bot, a mesma linha em texto normal.
- **O quadro tem hora e perde a validade se o computador cair (Nei, 30/12/2026: "se for dado anterior teria que colocar um novo dado quando subir e recuperar").** A última linha traz a hora em que você conferiu: "Situação (15:21): …". Se a máquina reiniciou depois da sua última resposta, confira tudo de novo e dê um quadro novo: o que caiu, o que voltou, o que falta. "Pode sair, está rodando" só depois de conferir naquela hora.
- Fim da sua parte: comece a última linha com "Situação (HH:MM):" e diga se terminou, falhou, aguarda resposta ou segue em execução. Use `+ ` com "Pode fechar o terminal" quando não há trabalho dependente dele (por exemplo, quando o vigia `continua`, timer, systemd ou fila assume). Use `- ` com "NÃO feche o terminal" quando um processo ou uma espera ativa depende da sessão.
- **Pendências do pedido inteiro antes da Situação (Nei, 09/12/2026: "se você disser que pode sair e que vai rodar sozinho, tem de ser tudo").** Antes da linha "Situação", liste TUDO o que ainda falta do pedido/projeto (não só o passo de agora), uma linha por item, dizendo onde cada um fica:
  - `+ ⚙️ sozinho: <o quê> — <quem leva: continua nº, timer, fila, cron> <quando>` (só se já estiver registrado; cite o registro);
  - `+ 📱 no bot: <o quê> — <aprovação ou resposta que vai chegar no v3/inemaccbot>` (só se a mensagem já foi enviada);
  - `- 🖥️ no terminal: <o quê>` (depende desta sessão);
  - `- 🧠 precisa de você: <o quê>` (sem isso o trabalho não anda; a pergunta vai fora do bloco, numerada);
  - `+ 💤 guardado: <o quê>` (o Nei mandou deixar para depois; não é pergunta e não para nada).
  Sem pendência nenhuma, escreva "Pendências: nenhuma".
- **"Pode fechar o terminal" só quando nada precisa do Nei para continuar (Nei, 01/01/2027: "só pode dizer pode fechar se não precisa nada de mim para continuar").** Todo item pendente é ⚙️, 📱 ou 💤, e toda pergunta é 🔵 CONTINUO. Havendo 🖥️, 🧠 ou uma pergunta 🛑 PARO: linha vermelha, "NÃO feche o terminal", dizendo o que falta e o número da pergunta. Nunca diga "segue sozinho" de algo que não foi registrado em vigia, timer ou fila.
- Exemplo:
  ```diff
  - Terminei: Clima do DIA publicado no lives10
  + Próximo: Clima no Mundo às 18:00
  + ⚙️ sozinho: Clima no Mundo — timer clima-mundo, 18:00
  + 📱 no bot: aprovação da versão com avatar — pergunta enviada ao v3 (msg 2871)
  + Situação (17:40): terminei minha parte. Pode fechar o terminal: o resto é do timer e a sua resposta vai pelo bot.
  ```
- Exemplo com perguntas (as perguntas primeiro, fora do bloco; o bloco fecha a resposta):
  **1 · Casos sem fonte** — `🔵 CONTINUO sem esta resposta: ficam no guia, com o aviso` — tiro do guia?

  **2 · Título do vídeo** — **🛑 PARO E ESPERO esta resposta: o vídeo não é publicado** — qual dos dois títulos vai para o canal?

  ```diff
  - Terminei: guia dos casos
  + ⚙️ sozinho: tradução EN/ES — continua nº 412, 18:00
  - 🧠 precisa de você: escolher o título (pergunta 2)
  - Situação (17:40): NÃO feche o terminal, falta a sua resposta da pergunta 2.
  ```
- No bot (Telegram) os avisos são texto normal, sem bloco diff.
