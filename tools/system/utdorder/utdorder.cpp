// Copyright 2026 Randal A. Koene
// License TBD

/**
 * utdorder: suggest an order for a to-do stack of Nodes.
 *
 * Used by the "WORK UTD (suggested order)" page (fzgraphsearch-cgi.py with
 * suggest=on), which shows the WORK UTD Nodes in this order, gives them the
 * existing target dates in that order, and lets Randal adjust and apply as
 * with the plain drag-and-drop page.
 *
 * The Nodes of a Named Node List are put in this order (Node 20261128151446.1,
 * runway, Plan B package 7):
 *
 *   1. urgent: a fixed or exact active superior (looking up a few levels) is
 *      due within the horizon (default 14 days); earliest such superior first;
 *   2. someone may be waiting: the Node has a team member as a dependency;
 *   3. a hint: valuation above 3.0, or a priority above 0 on an Edge to a
 *      superior; highest first;
 *   4. everything else, in the current order (by target date).
 *
 * On top of that, a Node in the list always comes after the Nodes in the list
 * that it depends on (also through dependencies outside the list).
 *
 * For more about this, see README.md.
 */

#define FORMALIZER_MODULE_ID "Formalizer:Graph:UTDorder"

// std
#include <algorithm>
#include <map>
#include <set>
#include <vector>
#include <tuple>
#include <cstdio>

// core
#include "error.hpp"
#include "standard.hpp"
#include "TimeStamp.hpp"
#include "Graphinfo.hpp"
#include "html.hpp"

// local
#include "version.hpp"
#include "utdorder.hpp"

using namespace fz;

/// The local class derived from `formalizer_standard_program`.
utdorder uo;

utdorder::utdorder() : formalizer_standard_program(false), config(*this) {
    add_option_args += "L:j";
    add_usage_top += " -L <NNL-name> [-j]";
    usage_head.push_back("Suggest an order for a to-do stack of Nodes.\n");
    usage_tail.push_back(
        "Order: (1) urgent: a fixed or exact superior (a few levels up) due within\n"
        "the horizon, earliest first; (2) a team member is a dependency (someone may\n"
        "be waiting); (3) valuation above 3.0 or Edge priority above 0, highest\n"
        "first; (4) the rest in the current order. A Node always comes after the\n"
        "Nodes in the list that it depends on. Nothing is changed in the Graph.\n"
    );
}

void utdorder::usage_hook() {
    FZOUT("    -L order the Nodes in this Named Node List\n"
          "    -j JSON output (for the web page)\n");
}

bool utdorder::options_hook(char c, std::string cargs) {
    switch (c) {

    case 'L': {
        nnl_name = cargs;
        flowcontrol = flow_suggest;
        return true;
    }

    case 'j': {
        json = true;
        return true;
    }

    }

    return false;
}

bool uo_configurable::set_parameter(const std::string & parlabel, const std::string & parvalue) {
    CONFIG_TEST_AND_SET_PAR(horizon_seconds, "horizon_days", parlabel, (time_t) (86400.0*std::atof(parvalue.c_str())));
    CONFIG_TEST_AND_SET_PAR(superior_depth, "superior_depth", parlabel, (unsigned int) std::atoi(parvalue.c_str()));
    CONFIG_TEST_AND_SET_PAR(team_nnl_prefix, "team_nnl_prefix", parlabel, parvalue);
    CONFIG_TEST_AND_SET_PAR(team_nnl_exclude, "team_nnl_exclude", parlabel, parvalue);
    CONFIG_PAR_NOT_FOUND(parlabel);
}

void utdorder::init_top(int argc, char *argv[]) {
    ERRTRACE;
    init(argc, argv, version(), FORMALIZER_MODULE_ID, FORMALIZER_BASE_OUT_OSTREAM_PTR, FORMALIZER_BASE_ERR_OSTREAM_PTR);
}

Graph & utdorder::graph() {
    ERRTRACE;
    if (!graphmemman.get_Graph(graph_ptr)) {
        standard_exit_error(exit_resident_graph_missing, "Memory resident Graph not found.", __func__);
    }
    return *graph_ptr;
}

// ---------------------------------------------------------------------------

struct Entry {
    Node * node = nullptr;
    size_t current = 0;        ///< position in the current order (by target date)
    int group = 4;             ///< 1 urgent, 2 team, 3 hint, 4 rest
    double subkey = 0.0;       ///< within a group: smaller first
    std::string reason;
};

std::string short_text(const Node & node, size_t len = 60) {
    std::string text = remove_html(node.get_text().c_str());
    std::replace(text.begin(), text.end(), '\n', ' ');
    std::replace(text.begin(), text.end(), '\r', ' ');
    if (text.size() > len) text = text.substr(0, len) + "...";
    return text;
}

std::string json_escape(const std::string & s) {
    std::string out;
    for (char c : s) {
        switch (c) {
        case '"': out += "\\\""; break;
        case '\\': out += "\\\\"; break;
        case '\n': case '\r': case '\t': out += ' '; break;
        default:
            if ((unsigned char) c < 0x20) out += ' '; else out += c;
        }
    }
    return out;
}

/// The earliest fixed or exact active superior within `depth` levels (nullptr if none).
Node * earliest_fixed_superior(Node & node, unsigned int depth, std::set<Node*> & seen) {
    Node * best = nullptr;
    if (depth == 0) return best;
    for (const auto & edge : node.sup_Edges()) {
        Node * sup = edge->get_sup();
        if ((!sup) || (!sup->is_active()) || seen.count(sup)) continue;
        seen.insert(sup);
        if (sup->td_fixed() || sup->td_exact()) {
            if ((!best) || (sup->effective_targetdate() < best->effective_targetdate())) best = sup;
        }
        Node * above = earliest_fixed_superior(*sup, depth - 1, seen);
        if (above && ((!best) || (above->effective_targetdate() < best->effective_targetdate()))) best = above;
    }
    return best;
}

int suggest_order() {
    Named_Node_List_ptr nnl = uo.graph().get_List(uo.nnl_name);
    if (!nnl) {
        return standard_exit_error(exit_bad_request_data, "Named Node List '"+uo.nnl_name+"' not found.", __func__);
    }

    // Team members: Nodes in the team Named Node Lists.
    std::set<Node_ID_key> team;
    for (const auto & name : uo.graph().get_List_names()) {
        if ((name.rfind(uo.config.team_nnl_prefix, 0) == 0) && (name != uo.config.team_nnl_exclude)) {
            Named_Node_List_ptr tl = uo.graph().get_List(name);
            if (tl) for (const auto & nkey : tl->list) team.insert(nkey);
        }
    }

    // The current order: by target date, as the drag-and-drop page shows it.
    std::vector<Entry> entries;
    for (const auto & nkey : nnl->list) {
        Node * n = uo.graph().Node_by_id(nkey);
        if (n) {
            Entry e;
            e.node = n;
            entries.push_back(e);
        }
    }
    std::stable_sort(entries.begin(), entries.end(), [](const Entry & a, const Entry & b) {
        return a.node->effective_targetdate() < b.node->effective_targetdate();
    });

    time_t t_limit = ActualTime() + uo.config.horizon_seconds;
    std::map<Node*, size_t> index;
    for (size_t i = 0; i < entries.size(); ++i) {
        Entry & e = entries[i];
        e.current = i;
        index[e.node] = i;

        std::set<Node*> seen;
        Node * fixed_sup = earliest_fixed_superior(*e.node, uo.config.superior_depth, seen);
        if (fixed_sup && (fixed_sup->effective_targetdate() <= t_limit)) {
            e.group = 1;
            e.subkey = (double) fixed_sup->effective_targetdate();
            e.reason = "for " + fixed_sup->get_tdproperty_str() + " " + fixed_sup->get_id_str() + " due "
                       + TimeStampYmdHM(fixed_sup->effective_targetdate()) + ": " + short_text(*fixed_sup, 40);
            continue;
        }

        std::string member;
        for (const auto & edge : e.node->dep_Edges()) {
            Node * dep = edge->get_dep();
            if (dep && team.count(dep->get_id().key())) {
                member = short_text(*dep, 30);
                break;
            }
        }
        if (!member.empty()) {
            e.group = 2;
            e.reason = "team member as dependency: " + member;
            continue;
        }

        double hint = 0.0;
        if (e.node->get_valuation() > 3.0) hint = e.node->get_valuation() - 3.0;
        for (const auto & edge : e.node->sup_Edges()) {
            if (edge->get_priority() > hint) hint = edge->get_priority();
        }
        if (hint > 0.0) {
            e.group = 3;
            e.subkey = -hint;
            char buf[64];
            std::snprintf(buf, sizeof(buf), "priority hint %.2f", hint);
            e.reason = buf;
        }
    }

    // Dependencies within the list (also through Nodes outside the list): a Node
    // must come after the Nodes in the list it depends on.
    std::vector<std::set<size_t>> must_follow(entries.size()); // i -> list Nodes it depends on
    for (size_t i = 0; i < entries.size(); ++i) {
        std::set<Node*> seen;
        std::vector<Node*> stack = { entries[i].node };
        while (!stack.empty()) {
            Node * n = stack.back();
            stack.pop_back();
            for (const auto & edge : n->dep_Edges()) {
                Node * dep = edge->get_dep();
                if ((!dep) || (!dep->is_active()) || seen.count(dep)) continue;
                seen.insert(dep);
                auto it = index.find(dep);
                if ((it != index.end()) && (it->second != i)) must_follow[i].insert(it->second);
                stack.push_back(dep);
            }
        }
    }

    // Kahn's algorithm, always taking the best-ranked Node that is free to go next.
    auto rank = [&](size_t i) { return std::make_tuple(entries[i].group, entries[i].subkey, entries[i].current); };
    std::vector<size_t> waiting_on(entries.size(), 0);
    std::vector<std::vector<size_t>> unlocks(entries.size());
    for (size_t i = 0; i < entries.size(); ++i) {
        for (size_t d : must_follow[i]) {
            waiting_on[i]++;
            unlocks[d].push_back(i);
        }
    }
    std::set<std::tuple<int, double, size_t>> ready;
    for (size_t i = 0; i < entries.size(); ++i) if (waiting_on[i] == 0) ready.insert(rank(i));

    std::vector<size_t> order;
    std::vector<bool> placed(entries.size(), false);
    while (order.size() < entries.size()) {
        if (ready.empty()) { // a dependency cycle: take the best-ranked remaining Node
            size_t best = entries.size();
            for (size_t i = 0; i < entries.size(); ++i) {
                if ((!placed[i]) && ((best == entries.size()) || (rank(i) < rank(best)))) best = i;
            }
            ready.insert(rank(best));
            entries[best].reason += (entries[best].reason.empty() ? "" : "; ") + std::string("in a dependency cycle");
        }
        size_t i = std::get<2>(*ready.begin());
        ready.erase(ready.begin());
        if (placed[i]) continue;
        placed[i] = true;
        order.push_back(i);
        for (size_t j : unlocks[i]) {
            if ((--waiting_on[j] == 0) && (!placed[j])) ready.insert(rank(j));
        }
    }

    // Note dependency constraints that moved a Node after a lower-ranked one.
    for (size_t i = 0; i < entries.size(); ++i) {
        if (!must_follow[i].empty()) {
            std::string deps;
            for (size_t d : must_follow[i]) {
                if (!deps.empty()) deps += ", ";
                deps += entries[d].node->get_id_str();
            }
            entries[i].reason += (entries[i].reason.empty() ? "" : "; ") + std::string("after its dependencies ") + deps;
        }
    }

    std::string out;
    if (uo.json) {
        out = "[\n";
        for (size_t k = 0; k < order.size(); ++k) {
            const Entry & e = entries[order[k]];
            out += "  {\"id\": \"" + e.node->get_id_str() + "\", \"from\": " + std::to_string(e.current + 1)
                   + ", \"group\": " + std::to_string(e.group) + ", \"reason\": \"" + json_escape(e.reason) + "\"}"
                   + ((k + 1 < order.size()) ? ",\n" : "\n");
        }
        out += "]\n";
    } else {
        for (size_t k = 0; k < order.size(); ++k) {
            const Entry & e = entries[order[k]];
            char buf[32];
            std::snprintf(buf, sizeof(buf), "%4zu (was %4zu) ", k + 1, e.current + 1);
            out += buf + e.node->get_id_str() + "  " + short_text(*e.node, 50)
                   + (e.reason.empty() ? "" : "  [" + e.reason + "]") + "\n";
        }
    }
    FZOUT(out);
    return standard_exit_success("Suggested order for " + std::to_string(order.size()) + " Nodes.");
}

int main(int argc, char *argv[]) {
    ERRTRACE;

    uo.init_top(argc, argv);

    switch (uo.flowcontrol) {

    case flow_suggest: {
        return suggest_order();
    }

    default: {
        uo.print_usage();
    }

    }

    return standard.completed_ok();
}
