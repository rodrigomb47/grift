// Who each companion is, as numbers. SPOILER NOTE: characters are listed by the game's internal
// number only, and no profile encodes anything about the story.
//
// These are a first draft meant to be tuned by playing. 1.0 = average, 0 = does not care.
#pragma once
#include "types.hpp"

namespace thl {

struct Profile {
    CharId id;
    // battle
    double aggression;   // damage and advancing
    double finisher;     // extra pull toward kills
    double support;      // healing, armor, buffs for others
    double control;      // debuffs
    double duty;         // protecting the objective
    double caution;      // avoiding danger, fatigue and self-stun
    double showmanship;  // likes Special Attacks
    double sacrifice;    // willingness to use Last Resort
    double patience;     // leaves team AP unspent when nothing good is available
    double whim;         // randomness of choices
    CharId bond;         // someone they look after above all (0 = nobody)
    // spending
    double thrift;       // 0..1, share of the wallet they like to keep
    double focus;        // 0 = spreads upgrades out, 1 = maxes a favourite first
};

//   id   aggr fini supp ctrl duty caut show sacr pati whim bond thri focu
inline const Profile kProfiles[] = {
    { 2, 1.5, 1.0, 0.7, 0.8, 1.1, 0.4, 1.2, 1.0, 0.2, 0.7, 0, 0.00, 0.6},
    { 3, 1.4, 1.8, 0.4, 0.6, 1.0, 0.6, 0.9, 0.7, 0.8, 0.1, 0, 0.10, 0.9},
    { 4, 1.0, 1.0, 0.8, 1.3, 0.6, 0.3, 1.5, 1.8, 0.2, 1.5, 0, 0.00, 0.2},
    { 5, 1.1, 1.0, 1.1, 0.8, 1.1, 0.9, 0.9, 0.8, 0.6, 0.4, 0, 0.15, 0.5},
    { 6, 0.6, 0.7, 1.7, 0.8, 1.1, 1.5, 0.6, 0.4, 0.6, 0.3, 0, 0.25, 0.5},
    { 7, 0.9, 1.1, 0.9, 0.7, 0.7, 1.6, 1.0, 0.1, 0.5, 0.6, 0, 0.35, 0.4},
    { 8, 1.1, 1.0, 0.7, 1.2, 0.7, 0.8, 1.1, 0.7, 0.4, 0.5, 9, 0.10, 0.4},
    { 9, 1.0, 1.7, 0.7, 0.6, 0.9, 1.3, 0.7, 0.4, 1.4, 0.2, 8, 0.25, 0.9},
    {10, 0.6, 0.5, 1.4, 1.4, 1.5, 0.6, 0.4, 1.5, 0.6, 0.3, 0, 0.30, 0.6},
    {11, 0.5, 0.5, 2.0, 1.1, 1.2, 1.0, 0.7, 0.9, 0.7, 0.2, 0, 0.15, 0.7},
    {12, 0.8, 0.8, 0.9, 0.8, 1.9, 1.3, 1.2, 0.2, 0.5, 0.5, 0, 0.00, 0.3},
    {13, 1.4, 1.5, 0.7, 0.6, 1.2, 0.5, 1.5, 1.4, 0.5, 0.5, 0, 0.10, 1.0},
    {14, 1.1, 1.6, 0.6, 1.8, 0.7, 0.8, 0.8, 0.8, 0.8, 0.6, 0, 0.10, 0.7},
    {15, 1.4, 1.0, 1.0, 1.1, 1.1, 0.4, 1.6, 1.1, 0.2, 0.5, 0, 0.05, 0.5},
    {16, 1.2, 1.2, 0.9, 0.7, 0.9, 0.8, 1.0, 0.7, 0.5, 0.5, 0, 0.10, 0.5},
};

// Anyone without a tuned entry still acts, with a balanced temperament.
inline Profile profileFor(CharId id) {
    for (const auto& p : kProfiles)
        if (p.id == id) return p;
    return {id, 1, 1, 1, 1, 1, 1, 1, 0.5, 0.5, 0.4, 0, 0.1, 0.5};
}

}  // namespace thl
