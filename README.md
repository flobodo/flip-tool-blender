# Flip Tool (Blender)

Plugin de animação para Roblox no Blender 4.4 e 5.0.

- **Flipar e Copiar Animação:** gira o `Armature` 180° e copia a animação pro rig `armature`.
- **Mira do Tronco**
- **Cotovelo só no X:** antebraço gira só no X, pulso no lugar, mãos na pose padrão. Não grava em bone de configuração (rotação travada).
- **Validação Roblox:** confere a dança com as regras de emote UGC (velocidade, distância, altura, separação de partes, duração).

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
