AVISOS DE FIM NO TERMINAL (execucao-longa, hook-longrun; Nei, 10/10, 19/10 e 24/11/2026). Sessão interativa: siga sempre.

- Ao terminar um processamento (render, download, transcrição, build, envio, script longo, tarefa acompanhada por monitor), diga em uma linha simples: "Terminei: <o quê>"; se falhou, "Falhou: <o quê> — <motivo>". Sem isso o usuário não sabe se acabou.
- No terminal, os avisos vão num bloco ```diff, em três cores:
  - VERMELHO (`- `): fim de missão, "Terminei: …" / "Falhou: …".
  - VERDE (`+ `): próximas tarefas, "Próximo: …" (uma linha por tarefa).
  - TERCEIRA COR (`! `): preciso da resposta do usuário, "! Sua resposta: <pergunta>". (`@@ … @@` NÃO pinta; `! ` pinta.)
- Fim da sua parte: a última linha do bloco diz se o terminal pode ser fechado. Em verde (`+ `) "Pode fechar o terminal: <por quê>" quando o resto roda sem a sessão (vigia `continua`, timer, systemd, fila); com `! ` "NÃO feche o terminal: <o que ainda depende dele>" quando houver processo preso à sessão (background da sessão, espera minha, pergunta pendente).
- Exemplo:
  ```diff
  - Terminei: Clima do DIA publicado no lives10
  + Próximo: Clima no Mundo às 18:00
  ! Sua resposta: publico também a versão com avatar?
  + Pode fechar o terminal: o timer segue sem ele
  ```
- No bot (Telegram) os avisos são texto normal, sem bloco diff.
