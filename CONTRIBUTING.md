# Como contribuir

Obrigado por querer ajudar! Toda mudança entra no projeto por **Pull Request** (PR), que é revisado antes
de ir para a branch `main`.

## Passo a passo

1. **Faça um fork** do repositório (botão *Fork* no GitHub). Se você foi adicionado como colaborador,
   pode criar a branch direto no repositório.
2. Crie uma branch com um nome que diga o que ela faz, por exemplo `filtro-volume` ou `corrige-painel-velas`.
3. Faça as mudanças e rode os testes na pasta do projeto:
   ```
   python -m testes.teste_offline
   ```
   Todas as linhas precisam mostrar `OK`. Se a mudança cria uma regra nova, acrescente um teste para ela
   em `testes/teste_offline.py`.
4. Se a mudança altera alguma regra do robô, atualize também o [REGRAS.md](REGRAS.md) (e o
   [README.md](README.md), se for algo que o usuário precisa saber).
5. Abra o Pull Request para a branch `main` e preencha o modelo que aparece. No GitHub roda sozinha só
   uma conferência de segurança (nenhum arquivo de chaves ou de dados e a trava da conta Demo intacta);
   os testes offline são responsabilidade de quem abre o PR. O PR só entra com a aprovação do dono do projeto.

## Regras de segurança (obrigatórias)

Estas regras protegem o dinheiro de quem usa o robô. PRs que quebrem alguma delas não serão aceitos.

- **Conta real só no modo produção, com as travas dele.** Não remova nem afrouxe a trava `URL_DEMO` em
  `bot/config.py`, a frase de confirmação do painel nem a conferência de permissões da chave em
  `iniciar_robo.py` (o robô não pode operar com chave que saca ou transfere). Nos modos papel e demo, a Binance
  real (`URL_PRODUCAO`) só pode ser usada para **ler preços públicos**, sem chaves.
- **Nunca envie chaves.** O arquivo `chaves.env` está no `.gitignore` e não pode ir para o repositório.
  Também não coloque chaves, senhas ou tokens no código, nos testes ou nos exemplos.
- **Sem saque.** O código não pode ter nenhuma chamada de saque ou transferência.
- **Chaves nunca saem do `chaves.env`.** O painel e o log não podem mostrar a chave secreta.
- **Não envie seus dados.** A pasta `dados/` (bancos e logs) é de cada pessoa e fica fora do repositório.

## Estilo do projeto

- Só a **biblioteca padrão do Python** (3.10 ou mais novo): nada de `pip install`. Isso mantém o robô
  fácil de rodar para quem não é programador.
- Código, comentários, mensagens do log e textos do painel em **português**, em linguagem simples.
- Mudanças em `config.json` precisam continuar funcionando para quem já usa o robô (valores novos devem ter
  um padrão quando não existirem no arquivo).
- Mudanças de estratégia: se possível, mostre no PR um teste com dados históricos ou o resultado da
  comparação ao vivo (`COMPARAR_ESTRATEGIAS.bat`).

## Aviso

Este projeto é uma ferramenta de estudo, não uma recomendação de investimento.
