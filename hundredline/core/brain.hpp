// Chooses what companions do on the player's phase, in place of player input.
#pragma once
#include <algorithm>
#include <cmath>
#include <map>
#include <vector>
#include "personality.hpp"

namespace thl {

inline bool allowed(const Action& a, const Situation& s) {
    if (a.actor == kPlayer) return false;
    if (a.ap > s.ap) return false;
    // Free will stops short of throwing the battle.
    if (a.kind == Kind::LastResort && s.allyDeathLoses && !a.winsBattle) return false;
    return true;
}

// How much this character likes this action. Waiting is worth `patience`.
inline double appeal(const Profile& p, const Action& a, const Situation& s) {
    if (a.kind == Kind::Wait) return p.patience;
    if (a.winsBattle) return 1000.0 - a.ap;

    double v = p.aggression * (a.damage + 0.8 * a.advance)
             + p.finisher * 2.0 * a.kills
             + p.support * (1.0 * a.healing + 0.35 * a.armor + 0.9 * a.buffs)
             + p.control * 0.9 * a.debuffs
             + p.duty * a.baseDefense * (s.objectiveThreatened ? 6.0 : 2.0);
    if (p.bond) v += 1.5 * a.siblingHelp;

    const bool doesSomething = a.damage > 0 || a.kills || a.healing > 0 || a.armor > 0 ||
                               a.buffs || a.debuffs || a.baseDefense > 0 || a.advance > 0;
    if (!doesSomething) return -1.0;  // never burn AP on nothing

    if (a.kind == Kind::LastResort) {
        v = v * p.sacrifice - 9.0;    // the character is out until the next wave
    } else {
        v -= p.caution * (3.0 * a.danger + (a.causesFatigue ? 0.6 : 0.0));
        if (a.selfStun) v -= p.caution * 1.5;
        if (a.kind == Kind::Special) v += p.showmanship * 1.5 - 2.0;
    }
    return v - 0.8 * a.ap;            // AP is the whole team's
}

struct Choice {
    const Action* action = nullptr;   // null = everyone is content to stop
    double score = 0;
};

// One step: every companion settles on a favourite, then the most eager one goes.
// `legal` must be rebuilt after each executed action.
inline Choice decide(const std::vector<Action>& legal, const Situation& s, Rng& rng) {
    std::map<CharId, Choice> favourite;
    for (const auto& a : legal) {
        if (a.kind == Kind::Wait || !allowed(a, s)) continue;
        const Profile p = profileFor(a.actor);
        const double base = appeal(p, a, s);
        if (base <= p.patience) continue;  // whim picks between good ideas, never adds bad ones
        const double score = base + p.whim * (rng.unit() * 2.0 - 1.0);
        auto& f = favourite[a.actor];
        if (!f.action || score > f.score) f = {&a, score};
    }
    Choice best;
    for (const auto& [id, c] : favourite)
        if (!best.action || c.score > best.score) best = c;
    return best;
}

// The game side of a battle. Implemented against the real game once its internals are known.
struct BattlePort {
    virtual ~BattlePort() = default;
    virtual Situation situation() = 0;
    virtual std::vector<Action> legalActions() = 0;
    virtual bool execute(const Action&) = 0;  // false = the game refused it
    virtual bool finished() = 0;
};

// Runs the companions' whole turn. Returns the number of actions taken.
// The cap and the refusal check guarantee the game can never hang here.
inline int runCompanions(BattlePort& game, Rng& rng, int cap = 64) {
    int done = 0;
    while (done < cap && !game.finished()) {
        const auto legal = game.legalActions();
        const Choice c = decide(legal, game.situation(), rng);
        if (!c.action || !game.execute(*c.action)) break;
        ++done;
    }
    return done;
}

}  // namespace thl
