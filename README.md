# veiculos-novos-gta6

Cadastra **veículos novos** no GTA VI (Xbox 1.0.2.1, no PC pelo emulador), clonando um veículo que já existe e dando um nome próprio ao clone. O veículo original não é alterado.

Exemplo: `buzz_sherman=rhino` cria o `buzz_sherman`, um tanque com cópia própria de tudo que o rhino tem.

## O que é copiado
| O quê | Onde |
|---|---|
| modelos (`<base>*.zft`, `.zdr`) com o nome novo | `levels.rpf/.../vehicles_<categoria>.rpf/` |
| arquétipos (rodas, caixa, ossos) | `vehicles_<categoria>.zmt` (PSIN) |
| lista de veículos carregados | `vehicle_metadata.rpf/vehiclecontent.zmt` (PSIN) |
| pasta de metadados | `vehicle_metadata.rpf/<novo>/{vehicleinfo,handlinginfo,hullinfo,vehicleinfostr,lights}.zmt` |
| metadados juntos | `vehicle_metadata.rpf/lights_and_vehicleinfo.zmt` (cópia profunda dos objetos, `pso_clonar.py`) |
| assentos e entradas | `transport_metadata.rpf/.../transportinfo.zmt` (PSIN) |
| handling | `data.rpf/data/vehiclehandling.zmt` (PSIN) |
| tintas e luzes de longe | `common.rpf/data/vehicles/compressedrecipetints.meta`, `distantlights.meta` |

Nos itens copiados, os nomes do base viram nomes do novo:
- o próprio nome (joaat e name64);
- os nomes que começam com `<base>_` (receitas como `RHINO_MAIN`, peças como `rhino_turret_2mod`);
- os nomes próprios dos objetos do vehicleinfo do base, que ganham um hash novo. Assim nada do clone colide com o original.

Nas tabelas compartilhadas, os itens novos entram no fim de cada bloco (as referências PSIN são bloco + deslocamento), e o checksum `CHKS` é refeito.

## Uso
Baixe a release: `novo_veiculo.exe` vem junto com o `vicerpf.exe` do [vicerpf-buzzacaro](https://github.com/Buzzacar0/vicerpf-buzzacaro). Esse vicerpf é obrigatório, porque o original não aceita `.zft` novos.

```
novo_veiculo --jogo "D:\GTA6" <pasta_do_mod> buzz_sherman=rhino buzz_lvt4=blade500 --pintura FFFFFFFF
vicerpf mod check "D:\GTA6" <pasta_do_mod>
```
- `--pintura` troca a cor das receitas do clone (RRGGBBAA em hex; FFFFFFFF = branco).
- `--nomes names.txt` (opcional) é a lista de nomes do vicerpf; ela ajuda a achar os nomes `<base>_...`.
- A pasta do mod sai no formato do `vicerpf mod pack`.

Para trocar o modelo 3D do clone, edite os `.zft` copiados. Uma textura nova vai como `data/ttdb/vehicles/ttdb_vehicles.ttpf/<nome>@<modelo>.png`.

## Limites conhecidos
- O áudio do veículo (`core.metadata`) e os limites de interação (`vehicle_interaction_bounds`) não são clonados.
- Testado offline: `vicerpf mod check` e releitura dos arquivos. Não testado dentro do jogo.

Este repositório não inclui nenhum arquivo do jogo.

## Créditos
Buzzacaro ([Buzzacar0](https://github.com/Buzzacar0)), com o Claude (Anthropic). Usa o [vicerpf](https://github.com/0x000NULL/vicerpf), de Ethan Aldrich (MIT).
