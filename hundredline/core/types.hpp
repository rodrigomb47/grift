// Plain data shared by the AI and the economy. Nothing here depends on the game binary.
#pragma once
#include <cstdint>
#include <string>
#include <vector>

namespace thl {

using CharId = int;               // the game's own character number (chr002 -> 2)
constexpr CharId kPlayer = 1;     // the main character: never controlled by the AI

enum class Kind { Attack, Special, LastResort, Support, Guard, Move, Wait };

// One legal thing a character could do right now, with its predicted outcome.
// The game adapter fills these in; it must only offer moves the game itself allows.
struct Action {
    int id = 0;                   // adapter's handle, used to execute it
    CharId actor = 0;
    int skill = 0;                // game skill id, e.g. 1002111
    Kind kind = Kind::Wait;
    int ap = 0;
    double damage = 0;            // total HP removed from enemies (no overkill)
    int kills = 0;
    double healing = 0;           // HP actually restored to allies
    double armor = 0;             // armor granted, all allies
    int buffs = 0;                // attack/move buffs and cures landed on allies
    int debuffs = 0;              // debuffs landed on enemies
    double siblingHelp = 0;       // share of the healing/armor/buffs that lands on `Profile::bond`
    double baseDefense = 0;       // 0..1, how much this relieves a threat to the defended objective
    double advance = 0;           // 0..1, how much closer to useful targets it ends
    double danger = 0;            // 0..1, expected share of the actor's current HP lost next enemy turn
    bool selfStun = false;
    bool causesFatigue = false;
    bool winsBattle = false;
};

struct Situation {
    int ap = 0;                   // team AP pool, shared with the player
    bool allyDeathLoses = false;  // this battle is lost if any ally falls
    bool objectiveThreatened = false;
};

// Small deterministic generator, so a battle can be replayed from its seed.
struct Rng {
    std::uint64_t s;
    explicit Rng(std::uint64_t seed) : s(seed) {}
    double unit() {
        std::uint64_t z = (s += 0x9E3779B97F4A7C15ull);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return double((z ^ (z >> 31)) >> 11) * (1.0 / 9007199254740992.0);
    }
};

}  // namespace thl
