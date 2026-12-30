// Battle point (BP) rewards, one wallet per character, and companions' own shopping.
#pragma once
#include <algorithm>
#include <limits>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <vector>
#include "personality.hpp"

namespace thl {

using Points = std::int64_t;

struct Upgrade {
    int id = 0;                 // e.g. 1002113
    CharId owner = 0;
    Points cost = 0;
    bool unlocked = false;      // the game's other requirements (grades, materials) are met
    int skill() const { return id / 10; }
    int level() const { return id % 10; }
};

class Ledger {
public:
    Points balance(CharId id) const {
        auto it = wallets_.find(id);
        return it == wallets_.end() ? 0 : it->second;
    }
    Points total() const {
        Points t = 0;
        for (const auto& [id, v] : wallets_) t += v;
        return t;
    }
    bool isGone(CharId id) const { return gone_.count(id) != 0; }

    // Doubles the game's reward and splits it equally between everyone who took part, including
    // those knocked out. `battle` must differ per completed battle: a repeat pays nothing, so
    // retrying a wave or a hook that fires twice cannot pay double.
    bool award(std::uint64_t battle, Points base, std::vector<CharId> team) {
        if (base <= 0 || base > std::numeric_limits<Points>::max() / 4) return false;
        dropGone(team);
        if (team.empty() || !paid_.insert(battle).second) return false;
        split(base * 2, team);
        return true;
    }

    // Story loss only (never a battle knockout). The wallet goes to the survivors.
    void permanentLoss(CharId id, std::vector<CharId> survivors) {
        if (id == kPlayer || !gone_.insert(id).second) return;
        dropGone(survivors);
        if (survivors.empty()) survivors.push_back(kPlayer);
        const Points estate = balance(id);
        wallets_.erase(id);
        if (estate > 0) split(estate, survivors);
    }

    bool spend(CharId id, Points cost) {
        if (cost < 0 || isGone(id) || balance(id) < cost) return false;
        wallets_[id] -= cost;
        return true;
    }

    // Points from outside battles (they stay with the player, as in the base game).
    void deposit(CharId id, Points v) { if (v > 0 && !isGone(id)) wallets_[id] += v; }

    // Stored next to each save slot, so loading a save also restores its wallets.
    std::string save() const {
        std::ostringstream o;
        o << "THLWALLET 1\n";
        for (const auto& [id, v] : wallets_) o << "w " << id << ' ' << v << '\n';
        for (CharId id : gone_) o << "g " << id << '\n';
        for (auto b : paid_) o << "p " << b << '\n';
        o << "end\n";
        return o.str();
    }
    static std::optional<Ledger> load(const std::string& text) {
        std::istringstream in(text);
        std::string word;
        int version = 0;
        if (!(in >> word >> version) || word != "THLWALLET" || version != 1) return std::nullopt;
        Ledger l;
        while (in >> word) {
            if (word == "end") return l;
            if (word == "w") {
                CharId id; Points v;
                if (!(in >> id >> v) || v < 0) return std::nullopt;
                l.wallets_[id] = v;
            } else if (word == "g") {
                CharId id;
                if (!(in >> id)) return std::nullopt;
                l.gone_.insert(id);
            } else if (word == "p") {
                std::uint64_t b;
                if (!(in >> b)) return std::nullopt;
                l.paid_.insert(b);
            } else return std::nullopt;
        }
        return std::nullopt;  // truncated file
    }

private:
    void dropGone(std::vector<CharId>& ids) const {
        std::sort(ids.begin(), ids.end());
        ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
        ids.erase(std::remove_if(ids.begin(), ids.end(), [&](CharId i) { return isGone(i); }), ids.end());
    }
    // Equal shares; points that do not divide evenly go to whoever has least. None are lost.
    void split(Points amount, std::vector<CharId> to) {
        std::stable_sort(to.begin(), to.end(), [&](CharId a, CharId b) { return balance(a) < balance(b); });
        const Points n = Points(to.size()), each = amount / n;
        Points extra = amount % n;
        for (CharId id : to) {
            wallets_[id] += each + (extra > 0 ? 1 : 0);
            if (extra > 0) --extra;
        }
    }
    std::map<CharId, Points> wallets_;
    std::set<CharId> gone_;
    std::set<std::uint64_t> paid_;
};

// What `who` wants to buy next, or nothing. Never the player, never someone else's upgrade.
// `uses` = how often they used each skill in battle: people invest in what they actually use.
inline std::optional<Upgrade> wantToBuy(CharId who, const Ledger& l, const std::vector<Upgrade>& shop,
                                        const std::map<int, int>& uses, Rng& rng) {
    if (who == kPlayer || l.isGone(who)) return std::nullopt;
    const Profile p = profileFor(who);
    const Points money = l.balance(who);
    // Savings are a cushion, not a ban: they can be dipped into for a much-used skill.
    const Points comfortable = Points(double(money) * (1.0 - p.thrift));
    std::optional<Upgrade> best;
    double bestScore = 0;
    for (const auto& u : shop) {
        if (u.owner != who || !u.unlocked || u.cost < 0 || u.cost > money) continue;
        auto it = uses.find(u.skill());
        const int used = it == uses.end() ? 0 : it->second;
        double score = 2.0 + std::min(used, 20) * 0.15;
        score += p.focus * u.level() * 0.6 - (1.0 - p.focus) * u.level() * 0.6;
        if (u.cost > comfortable) score -= 3.0;
        score += p.whim * rng.unit();
        if (score > bestScore) { bestScore = score; best = u; }
    }
    return best;
}

}  // namespace thl
