# Companion autonomy mod for The Hundred Line

You control only the main character. Companions fight by personality, earn their own points, and
spend them on themselves.

**Status: not playable yet.** The decision-making and the economy are written and tested on their own.
They are not connected to the game: that needs facts from an installed copy (see `probe/`).
This file has no story spoilers. The code lists characters by number only.

## Rules

| Topic | Behaviour |
|---|---|
| Your turn | You act first. When you end your turn, companions act with the AP left in the team pool, then the enemies go. |
| Choices | Any move the game allows, including Special Attack and Last Resort, weighed by personality. They may also save AP. |
| One limit | No Last Resort in battles that are lost if any ally falls, unless it wins the battle. |
| Reward | The game's battle points are doubled, then split equally between everyone who took part, you included. Knocked-out members count. Points that do not divide evenly go to whoever has least. |
| Retries | Each battle pays once. |
| Permanent loss | If the game ever removes a character for good, their wallet is split between the others. Battle knockouts never count. |
| Shopping | Companions buy only their own upgrades, and only when the game's other requirements are met. They may use the shared crafting materials. You buy yours. Shared purchases and points earned outside battles are yours. |
| Saves | Wallets are stored per save slot, so loading a save restores them. |

## Layout

- `core/brain.hpp`: picks companions' actions. `core/personality.hpp`: the numbers to tune.
- `core/economy.hpp`: rewards, wallets, inheritance, shopping.
- `tests/`: `g++ -std=c++17 tests/test_core.cpp -o t && ./t`
- `probe/`: Windows tool that collects what is needed to connect the mod. It only reads the game folder.

## Still to do

1. Find the battle, reward, shop and save code in the game (from the probe, then the game itself).
2. Implement `BattlePort` against it, and hook rewards, the shop and saves.
3. Show companions' wallets in game.
4. Tune personalities by playing.

Game rules were taken from the in-game help text in the public fan translation
`nox-traducciones/the-hundred-line`. No game files or translation text are included here.
