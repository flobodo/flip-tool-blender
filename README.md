# Flip Tool (Blender)

Plugin de animação para Roblox no Blender 4.4 e 5.0.

- **Flipar e Copiar Animação:** gira o `Armature` 180° e copia a animação pro rig `armature`.
- **Mira do Tronco**
- **Cotovelo só no X:** antebraço gira só no X, pulso no lugar, mãos na pose padrão. Não grava em bone de configuração (rotação travada).
- **Validação Roblox:** confere a dança com as regras de emote UGC (velocidade, distância, altura, separação de partes, duração). Os limites são os que a Roblox usa hoje e ficam nas preferências do addon; o botão **Buscar limites da Roblox** (em Limites) lê os valores do dia, porque a Roblox muda esses números sem avisar.
- **Entrega:** escreva o seu nome, o nome da dança e clique em **Enviar dança**. O plugin faz o bake do RBX Animations e entrega a dança. Não precisa de conta nem de token.

## Entregar uma dança

1. No painel do RBX Animations, escolha o rig (o mesmo de quando você usa o Bake). Se o campo ficar vazio (acontece quando um armature é apagado ou importado depois da escolha), o Flip Tool usa o rig selecionado ou o único rig R15 da cena e avisa qual usou.
2. No Flip Tool, em **Entrega**, escreva **Seu nome**. Fica salvo para as próximas vezes.
3. O nome da dança é o nome do arquivo `.blend`. Só escreva no campo se quiser outro nome.
4. Clique em **Enviar dança**. O painel avisa quando chegou.

**Dança já enviada:** o painel mostra **Já enviada** com a data e apaga o botão de enviar. Se precisar mandar uma versão corrigida, clique em **Reenviar para atualizar** e confirme: a nova troca a que está lá (a anterior fica no histórico). Se o mesmo arquivo `.blend` já foi enviado com outro nome, o painel avisa e oferece **Usar o nome já enviado**, para não ficar a mesma dança em dobro.

O bake também fica no clipboard, como no botão Bake.

O plugin só envia: ele não lê nem baixa as danças de ninguém. A única pergunta que ele faz ao servidor é se você (o nome do campo **Seu nome**) já entregou aquela dança. O endereço de entrega vem do arquivo `entrega.json` deste repositório.

## Instalar

1. Baixe `armature_flip_reset.py` do [último release](https://github.com/flobodo/flip-tool-blender/releases/latest).
2. Blender → Edit → Preferences → Add-ons → Install from Disk → escolha o arquivo. Não renomeie o arquivo.
3. Painel na barra lateral (N) → aba **Flip Tool**.

## Atualizar

O plugin procura versão nova sozinho quando o Blender abre (precisa de **Allow Online Access** ligado nas Preferences; se estiver desligado, clique no botão de atualizar no rodapé do painel).
Quando aparecer **Versão nova**, clique em **Atualizar agora** e depois em **Recarregar plugin**. A versão anterior fica salva ao lado como `armature_flip_reset.py.bak`.

## Publicar versão nova (dono)

1. Suba o número em `bl_info["version"]` (ex: `(1, 5, 1)`).
2. Commit e push.
3. `gh release create v1.5.1 armature_flip_reset.py --title "1.5.1 - o que mudou"`

A tag precisa bater com a versão do `bl_info`, senão o plugin recusa a atualização.
