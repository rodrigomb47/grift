#include <cstdio>
#include <cstdlib>
#include "../core/brain.hpp"
#include "../core/economy.hpp"
using namespace thl;

static int failures = 0;
#define CHECK(x) do { if (!(x)) { ++failures; std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #x); } } while (0)

static Action act(int id, CharId who, Kind k, int ap, double dmg = 0, int kills = 0) {
    Action a; a.id = id; a.actor = who; a.kind = k; a.ap = ap; a.damage = dmg; a.kills = kills; return a;
}

struct Fake : BattlePort {
    int ap = 6; bool refuse = false; std::vector<CharId> log;
    Situation situation() override { Situation s; s.ap = ap; return s; }
    std::vector<Action> legalActions() override {
        std::vector<Action> v;
        for (CharId c : {1, 2, 9, 11}) v.push_back(act(c, c, Kind::Attack, 1, 3, 0));
        return v;
    }
    bool execute(const Action& a) override {
        if (refuse) return false;
        CHECK(a.ap <= ap); ap -= a.ap; log.push_back(a.actor); return true;
    }
    bool finished() override { return false; }
};

int main() {
    // --- economy ---
    Ledger l;
    CHECK(l.award(1, 100, {1, 2, 3}));
    CHECK(l.total() == 200);                               // doubled, nothing lost to rounding
    for (CharId c : {1, 2, 3}) CHECK(l.balance(c) == 66 || l.balance(c) == 67);
    CHECK(!l.award(1, 100, {1, 2, 3}) && l.total() == 200); // same battle never pays twice
    CHECK(l.award(2, 50, {1, 1, 4}) && l.balance(4) == 50 && l.total() == 300);
    CHECK(!l.award(3, 0, {1}) && !l.award(4, 10, {}));
    CHECK(l.award(4, 10, {1}));                            // a rejected award does not use up the id

    const Points before = l.total(), three = l.balance(3), four = l.balance(4);
    l.permanentLoss(3, {1, 2, 3, 4});
    CHECK(l.balance(3) == 0 && l.total() == before && l.balance(4) >= four + three / 3);
    l.permanentLoss(3, {1, 2});
    CHECK(l.total() == before);
    l.permanentLoss(kPlayer, {2});
    CHECK(!l.isGone(kPlayer));
    CHECK(l.award(5, 30, {1, 3}) && l.balance(3) == 0);

    auto r = Ledger::load(l.save());
    CHECK(r && r->save() == l.save() && !r->award(5, 30, {1}));
    CHECK(!Ledger::load("") && !Ledger::load("THLWALLET 1\nw 2 50\n") && !Ledger::load("THLWALLET 1\nw 2 -5\nend\n"));
    CHECK(!l.spend(2, l.balance(2) + 1) && !l.spend(2, -1));

    // --- shopping ---
    Rng rng(7);
    Ledger w; w.deposit(3, 500); w.deposit(1, 999);
    std::vector<Upgrade> shop{{1001112, 1, 10, true}, {1002112, 2, 10, true}, {1003112, 3, 100, true},
                              {1003122, 3, 100, true}, {1003134, 3, 100, false}, {1003133, 3, 9999, true}};
    CHECK(!wantToBuy(kPlayer, w, shop, {}, rng));
    for (int i = 0; i < 200; ++i) {
        auto u = wantToBuy(3, w, shop, {{100312, 20}}, rng);
        CHECK(u && u->id == 1003122);                      // the skill they use most
    }

    // --- brain ---
    Situation s; s.ap = 3;
    Action mine = act(1, kPlayer, Kind::Attack, 0, 50, 5);
    CHECK(!decide({mine}, s, rng).action);                 // never moves the player's character
    CHECK(!decide({act(2, 2, Kind::Attack, 4, 50, 5)}, s, rng).action); // cannot overspend AP
    CHECK(!decide({act(2, 2, Kind::Move, 1)}, s, rng).action);          // no pointless actions
    Action last = act(3, 4, Kind::LastResort, 0, 20, 5);
    CHECK(decide({last}, s, rng).action);
    s.allyDeathLoses = true;
    CHECK(!decide({last}, s, rng).action);
    last.winsBattle = true;
    CHECK(decide({last}, s, rng).action);
    s.allyDeathLoses = false;

    // Same situation, different people: a brawler hits, a medic heals.
    int differ = 0;
    for (int i = 0; i < 100; ++i) {
        auto pick = [&](CharId c) {
            Action hit = act(1, c, Kind::Attack, 1, 3), heal = act(2, c, Kind::Support, 1);
            heal.healing = 3;
            return decide({hit, heal}, s, rng).action->id;
        };
        differ += pick(2) == 1 && pick(11) == 2;
    }
    CHECK(differ == 100);

    Fake f; 
    CHECK(runCompanions(f, rng) == 6 && f.ap == 0);
    for (CharId c : f.log) CHECK(c != kPlayer);
    Fake g; g.refuse = true;
    CHECK(runCompanions(g, rng) == 0);                     // a refusal ends the turn, no hang
    Fake h; h.ap = 100000;
    CHECK(runCompanions(h, rng) == 64);

    std::printf(failures ? "%d failed\n" : "all passed\n", failures);
    return failures != 0;
}
