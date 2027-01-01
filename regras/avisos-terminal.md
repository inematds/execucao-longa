AVISOS DE FIM NO TERMINAL (execucao-longa, hook-longrun; Nei, 10/10, 19/10, 24/11/2026 e 01/01/2027). Sessão interativa: siga sempre.

- Ao terminar um processamento (render, download, transcrição, build, envio, script longo, tarefa acompanhada por monitor), diga em uma linha simples: "Terminei: <o quê>"; se falhou, "Falhou: <o quê> — <motivo>". Sem isso o usuário não sabe se acabou.
- **Ordem do fechamento, sempre a mesma (Nei, 01/01/2027: "coloca o terminei antes das perguntas"):**
  1. bloco ```diff com "Terminei: …" / "Falhou: …";
  2. as perguntas numeradas, se houver, cada uma com a linha do destino logo abaixo;
  3. bloco ```diff com a lista de ações: "Próximo: …" e as pendências;
  4. a linha "🧠 precisa de você", se houver;
  5. bloco ```diff com a "Situação (HH:MM): …", sempre a última linha da resposta.
  Sem pergunta e sem 🧠, junte tudo num bloco ```diff só, na mesma ordem.
- **Cores (Nei, 01/01/2027: "o vermelho e a lista de ações"; medido no Claude Code 2.1.358):**
  - VERMELHO (`- ` no bloco diff): só "Terminei: …" e "Falhou: …". Nada mais é vermelho.
  - VERDE (`+ ` ou `! ` no bloco diff, saem iguais): "Próximo: …", as pendências e a "Situação".
  - AMARELO-MOSTARDA: a marca `P1:` da pergunta. Só pinta num bloco ```bat com a marca no começo da linha; a frase fica branca.
  - AZUL (trecho de código simples, a linha inteira entre crases, fora de bloco): o destino da pergunta (⏸ / ▶) e a linha "🧠 precisa de você".
- Use "Próximo" para um passo de fato previsto (uma linha por tarefa) e pergunta só quando houver uma decisão ou informação necessária do usuário. Faça a pergunta em texto livre.
- **Cada pergunta é um par que se explica sozinho, e diz se o trabalho PARA ou CONTINUA sem a resposta (Nei, 16/12/2026, 30/12/2026 e 01/01/2027: "tem de ficar claro que aquela resposta não tem a ver com outra").** Um bloco ```bat por pergunta, com `P<n>: Sua resposta <n>: <pergunta>?`, e logo abaixo, fora do bloco, uma destas duas linhas em azul, com o número dela:
  - `⏸ PARO E ESPERO a resposta <n>: <o que fica parado>. RESPONDA, estou esperando. Para aceitar o padrão (<a escolha que você recomenda>), digite: <n> ok`
  - `▶ CONTINUO sem a resposta <n>: <o que faço, e com qual escolha>. Responda só se quiser mudar`. Só se for verdade: o trabalho segue agora ou já está em vigia, timer ou fila.
  **O fim da linha diz o que o Nei faz agora (Nei, 01/01/2027: "aí fica mais claro que você quer a resposta"):** na ⏸, "RESPONDA, estou esperando"; na ▶, "Responda só se quiser mudar".
  **Padrão na ⏸:** toda pergunta que tem uma escolha recomendada mostra qual é, e `<n> ok` aceita essa escolha; "ok" sem número só vale quando há uma ⏸ aberta; com duas ou mais, pergunte a qual delas ele responde. Sem recomendação honesta (só ele sabe a informação), tire a frase do padrão. O "ok" vale só para o que está escrito no parêntese: gasto, API, exclusão ou publicação só contam como aprovados se o parêntese disser isso com todas as letras, e o que exige aprovação uma a uma continua uma a uma. Não escreva "clique": no terminal não há o que clicar.
  Uma linha em branco entre um par e outro. Nunca juntar o destino de duas perguntas numa linha, nem escrever só "assumo". Mantenha o texto "Sua resposta <n>:", é por ele que o painel Mosaico reconhece a pergunta. O Nei responde pelo número ("1 sim", "1 ok").
- **O quadro tem hora e perde a validade se o computador cair (Nei, 30/12/2026: "se for dado anterior teria que colocar um novo dado quando subir e recuperar").** A última linha traz a hora em que você conferiu: "Situação (15:21): …". Se a máquina reiniciou depois da sua última resposta, confira tudo de novo e dê um quadro novo: o que caiu, o que voltou, o que falta. "Pode sair, está rodando" só depois de conferir naquela hora.
- Fim da sua parte: comece a última linha com "Situação (HH:MM):" e diga se terminou, falhou, aguarda resposta ou segue em execução. Use `+ ` com "Pode fechar o terminal" ou `! ` com "NÃO feche o terminal", pelo critério único do item "Pode fechar", abaixo.
- **Pendências do pedido inteiro antes da Situação (Nei, 09/12/2026: "se você disser que pode sair e que vai rodar sozinho, tem de ser tudo").** Liste TUDO o que ainda falta do pedido/projeto (não só o passo de agora), uma linha por item, dizendo onde cada um fica:
  - `+ ⚙️ sozinho: <o quê> — <quem leva: continua nº, timer, fila, cron> <quando>` (só se já estiver registrado; cite o registro);
  - `+ 📱 no bot: <o quê> — <aprovação ou resposta que vai chegar no v3/inemaccbot>` (só se a mensagem já foi enviada);
  - `! 🖥️ no terminal: <o quê>` (depende desta sessão);
  - `+ 💤 guardado: <o quê>` (o Nei mandou deixar para depois; não é pergunta e não para nada);
  - fora do bloco, em azul, depois dos outros: `🧠 precisa de você: <respostas 1 e 2, ou o que só ele pode fazer>` (sem isso o trabalho não anda).
  Sem pendência nenhuma, escreva "+ Pendências: nenhuma".
- **"Pode fechar o terminal" só quando nada precisa do Nei para continuar (Nei, 01/01/2027: "só pode dizer pode fechar se não precisa nada de mim para continuar").** É o único critério: todo item pendente é ⚙️, 📱 ou 💤, toda pergunta é ▶ CONTINUO e nenhum processo ou espera depende desta sessão. Havendo 🖥️, 🧠 ou uma pergunta ⏸ PARO: "NÃO feche o terminal", dizendo o que falta e o número da pergunta. Nunca diga "segue sozinho" de algo que não foi registrado em vigia, timer ou fila.
- Exemplo sem pergunta:
```diff
- Terminei: Clima do DIA publicado no lives10
+ Próximo: Clima no Mundo às 18:00
+ ⚙️ sozinho: Clima no Mundo — timer clima-mundo, 18:00
+ 📱 no bot: aprovação da versão com avatar — pergunta enviada ao v3 (msg 2871)
+ Situação (17:40): terminei minha parte. Pode fechar o terminal: o resto é do timer e a sua resposta vai pelo bot.
```
- Exemplo com perguntas:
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
- No bot (Telegram) os avisos são texto normal, sem bloco nenhum: a pergunta numerada e, abaixo dela, a linha PARO ou CONTINUO.
