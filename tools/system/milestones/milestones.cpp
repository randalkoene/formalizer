// Copyright 2026 Randal A. Koene
// License TBD

/**
 * milestones: let Milestone target dates follow their dependencies.
 *
 * A Milestone is an active Node with the Milestone topic (`roadmap` by default,
 * the same topic nodeboard uses for "Milestones Only"). For each Milestone this
 * program finds the latest target date among its open work:
 *
 *   - direct dependencies that are active, not repeating, have required time,
 *     and do not inherit their target date (inheriting Nodes follow their
 *     superiors, so they cannot also set the superior's date);
 *   - sub-Milestones (dependencies that are Milestones), with the date this
 *     program gives them, so the rule works through a chain of Milestones.
 *
 * Milestones with a variable or unspecified target date (and no repeat) get
 * that latest date (plus an optional offset). Fixed and exact Milestones keep
 * their date; when their open work is scheduled later, they are reported as
 * at risk. Milestones without open work are reported too.
 *
 * This is the Graph-wide, automatic form of nodeboard's "superior must change"
 * TD solution, limited to Milestones. It is a separate step from
 * `fzupdate -u`, so that it can be placed in processes and chains as needed
 * (typically right after `fzupdate -u`).
 *
 * For more about this, see README.md.
 */

#define FORMALIZER_MODULE_ID "Formalizer:Graph:Milestones"

// std
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <filesystem>
#include <algorithm>

// core
#include "error.hpp"
#include "standard.hpp"
#include "ReferenceTime.hpp"
#include "TimeStamp.hpp"
#include "Graphinfo.hpp"
#include "Graphmodify.hpp"
#include "tcpclient.hpp"
#include "html.hpp"

// local
#include "version.hpp"
#include "milestones.hpp"

using namespace fz;

/// The local class derived from `formalizer_standard_program`.
milestones ms;

milestones::milestones() : formalizer_standard_program(false), config(*this) {
    add_option_args += "udn:";
    add_usage_top += " [-u|-d|-n <milestone-ID>]";
    usage_head.push_back("Let Milestone target dates follow their dependencies.\n");
    usage_tail.push_back(
        "Milestones (Nodes with the configured Milestone topic, default 'roadmap')\n"
        "with a variable or unspecified target date get the latest target date\n"
        "among their open work: active, non-repeating dependencies with required\n"
        "time that do not inherit their target date, and sub-Milestones (with the\n"
        "date this program gives them). Fixed and exact Milestones keep their date\n"
        "and are reported when their open work is scheduled later. A Milestone\n"
        "moves earlier only by at least earlier_min_days (default 7); smaller\n"
        "earlier moves are only reported.\n"
        "\n"
        "Run it after 'fzupdate -u', so that dependencies already have their new\n"
        "Schedule dates. A report is written to the configured report_file.\n"
    );
}

void milestones::usage_hook() {
    FZOUT("    -u update Milestone target dates and write the report\n"
          "    -d dry-run: show the report, change nothing, write no report file\n"
          "    -n show how the date of one Milestone is found (changes nothing)\n");
}

bool milestones::options_hook(char c, std::string cargs) {
    switch (c) {

    case 'u': {
        flowcontrol = flow_update;
        return true;
    }

    case 'd': {
        flowcontrol = flow_update;
        dryrun = true;
        return true;
    }

    case 'n': {
        one_milestone = cargs;
        flowcontrol = flow_update;
        dryrun = true;
        return true;
    }

    }

    return false;
}

bool ms_configurable::set_parameter(const std::string & parlabel, const std::string & parvalue) {
    CONFIG_TEST_AND_SET_PAR(milestone_topic, "milestone_topic", parlabel, parvalue);
    CONFIG_TEST_AND_SET_PAR(offset_seconds, "offset_minutes", parlabel, 60*std::atol(parvalue.c_str()));
    CONFIG_TEST_AND_SET_PAR(min_change_seconds, "min_change_minutes", parlabel, 60*std::atol(parvalue.c_str()));
    CONFIG_TEST_AND_SET_PAR(earlier_min_seconds, "earlier_min_days", parlabel, (time_t) (86400.0*std::atof(parvalue.c_str())));
    CONFIG_TEST_AND_SET_PAR(report_file, "report_file", parlabel, parvalue);
    CONFIG_PAR_NOT_FOUND(parlabel);
}

void milestones::init_top(int argc, char *argv[]) {
    ERRTRACE;
    init(argc, argv, version(), FORMALIZER_MODULE_ID, FORMALIZER_BASE_OUT_OSTREAM_PTR, FORMALIZER_BASE_ERR_OSTREAM_PTR);
}

Graph & milestones::graph() {
    ERRTRACE;
    if (!graphmemman.get_Graph(graph_ptr)) {
        standard_exit_error(exit_resident_graph_missing, "Memory resident Graph not found.", __func__);
    }
    return *graph_ptr;
}

Graph_modifications & milestones::graphmod() {
    if (!graphmod_ptr) {
        if (segname.empty()) {
            standard_exit_error(exit_general_error, "Call prepare_Graphmod_shared_memory() before graphmod().", __func__);
        }
        graphmod_ptr = allocate_Graph_modifications_in_shared_memory(segname, segsize);
        if (!graphmod_ptr) {
            standard_exit_error(exit_general_error, "Unable to create shared segment for modifications requests (name="+segname+", size="+std::to_string(segsize)+')', __func__);
        }
    }
    return *graphmod_ptr;
}

void milestones::prepare_Graphmod_shared_memory(unsigned long _segsize) {
    segsize = _segsize;
    segname = unique_name_Graphmod(); // a unique name to share with `fzserverpq`
}

// ---------------------------------------------------------------------------

typedef std::map<Node_ID_key, Milestone_data> Milestone_map;

Topic_ID milestone_topic_id = 0;

bool is_milestone(const Node & node) {
    return node.in_topic(milestone_topic_id);
}

/// The [TAG] of a Milestone description, or "" if it has none.
std::string milestone_tag(const Node & node) {
    // Descriptions are HTML: tags such as <b> can sit around or inside "MILESTONE: [TAG]".
    std::string text = remove_html(node.get_text().c_str());
    auto start = text.find("MILESTONE:");
    if (start == std::string::npos) return "";
    start = text.find_first_not_of(" \t\r\n", start + 10);
    if ((start == std::string::npos) || (text[start] != '[')) return "";
    auto end = text.find(']', start);
    if ((end == std::string::npos) || (end - start > 80)) return "";
    return text.substr(start, end - start + 1);
}

/// A short one-line excerpt of a Node description.
std::string excerpt(const Node & node, size_t len = 70) {
    std::string text = remove_html(node.get_text().c_str());
    std::replace(text.begin(), text.end(), '\n', ' ');
    std::replace(text.begin(), text.end(), '\r', ' ');
    if (text.size() > len) text = text.substr(0, len) + "...";
    return text;
}

std::string days_str(time_t seconds) {
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%+.1f d", ((double) seconds) / 86400.0);
    return buf;
}

/**
 * Why a dependency does or does not count as open work of a Milestone.
 * Returns "" when it counts, and puts its target date in `t`.
 */
std::string dependency_skip_reason(Milestone_map & mmap, Node & dep, time_t & t, std::set<Node_ID_key> & visiting);

Milestone_data & compute(Milestone_map & mmap, Node & milestone, std::set<Node_ID_key> & visiting) {
    // std::map references stay valid when other elements are inserted during recursion.
    Milestone_data & data = mmap[milestone.get_id().key()];
    if (data.done) return data;

    data.node = &milestone;
    data.td_old = milestone.effective_targetdate();
    data.follows = milestone.is_movable() && (!milestone.get_repeats());

    visiting.insert(milestone.get_id().key());
    for (const auto & edge : milestone.dep_Edges()) {
        Node * dep = edge->get_dep();
        if (!dep) continue;
        time_t t = RTt_unspecified;
        if (!dependency_skip_reason(mmap, *dep, t, visiting).empty()) continue;
        data.open_deps++;
        if ((!data.latest_node) || (t > data.latest)) {
            data.latest = t;
            data.latest_node = dep;
        }
    }
    visiting.erase(milestone.get_id().key());

    if (data.follows && (data.open_deps > 0)) {
        // Decided here, not only in the report, so that a parent uses the date this Milestone really gets.
        data.td_candidate = data.latest + ms.config.offset_seconds;
        time_t diff = data.td_candidate - data.td_old;
        if (std::labs(diff) < ms.config.min_change_seconds) {
            data.td_new = data.td_old;
        } else if ((diff < 0) && (-diff < ms.config.earlier_min_seconds)) {
            data.td_new = data.td_old;
            data.earlier_held = true;
        } else {
            data.td_new = data.td_candidate;
        }
    }
    data.done = true;
    return data;
}

std::string dependency_skip_reason(Milestone_map & mmap, Node & dep, time_t & t, std::set<Node_ID_key> & visiting) {
    if (!dep.is_active()) return "not active";
    if (dep.get_repeats()) return "repeats";
    if (is_milestone(dep)) {
        if (visiting.count(dep.get_id().key())) return "dependency cycle";
        Milestone_data & sub = compute(mmap, dep, visiting);
        if (sub.follows) {
            if (sub.open_deps == 0) return "sub-Milestone without open work";
            t = sub.td_new;
        } else {
            t = sub.td_old; // a fixed or exact sub-Milestone counts with its own date
        }
        return "";
    }
    if (dep.get_required() <= 0) return "no required time (e.g. a team member or work group Node)";
    if (dep.td_inherit()) return "inherits its target date";
    t = dep.effective_targetdate();
    return "";
}

std::string milestone_line(const Milestone_data & d) {
    return d.node->get_id_str() + "  " + milestone_tag(*d.node);
}

bool request_batch_targetdates(const targetdate_sorted_Nodes & update_nodes) {
    ms.prepare_Graphmod_shared_memory(sizeof(TD_Node_shm)*update_nodes.size()*4 + 102400);
    Batchmod_targetdates_ptr batchmodtd_ptr = ms.graphmod().request_Batch_Node_Targetdates(update_nodes);
    if (!batchmodtd_ptr) {
        return standard_exit_error(exit_general_error, "Unable to prepare batch of Node target dates", __func__);
    }
    if (ms.graphmod().data.empty()) {
        return standard_exit_error(exit_missing_data, "Missing server request data", __func__);
    }
    Edit_flags editflags;
    editflags.set_Edit_targetdate();
    ms.graphmod().data.back().set_Edit_flags(editflags.get_Edit_flags());

    auto ret = server_request_with_shared_data(ms.get_segname(), ms.graph().get_server_port());
    if (ret != exit_ok) {
        return standard_exit_error(ret, "Graph server returned error.", __func__);
    }
    return true;
}

/// -n: show how the date of one Milestone is found.
int explain_one(Milestone_map & mmap) {
    Node * node = ms.graph().Node_by_idstr(ms.one_milestone);
    if (!node) {
        return standard_exit_error(exit_bad_request_data, "Node "+ms.one_milestone+" not found.", __func__);
    }
    if (!is_milestone(*node)) {
        return standard_exit_error(exit_bad_request_data, "Node "+ms.one_milestone+" does not have the Milestone topic '"+ms.config.milestone_topic+"'.", __func__);
    }
    std::set<Node_ID_key> visiting;
    Milestone_data & d = compute(mmap, *node, visiting);

    std::string out = "Milestone "+milestone_line(d)+"\n";
    out += "  target date "+TimeStampYmdHM(d.td_old)+" ("+node->get_tdproperty_str()+(node->get_repeats() ? ", repeats" : "")+")\n";
    out += "  dependencies:\n";
    for (const auto & edge : node->dep_Edges()) {
        Node * dep = edge->get_dep();
        if (!dep) continue;
        time_t t = RTt_unspecified;
        std::string reason = dependency_skip_reason(mmap, *dep, t, visiting);
        out += "    "+dep->get_id_str()+"  ";
        if (reason.empty()) {
            out += TimeStampYmdHM(t)+(is_milestone(*dep) ? "  sub-Milestone "+milestone_tag(*dep) : "  "+excerpt(*dep))+"\n";
        } else {
            out += "skipped: "+reason+"  "+excerpt(*dep, 50)+"\n";
        }
    }
    out += "  open work: "+std::to_string(d.open_deps);
    if (d.latest_node) {
        out += ", latest "+TimeStampYmdHM(d.latest)+" ("+d.latest_node->get_id_str()+")";
    }
    out += "\n";
    if (d.follows) {
        if (d.earlier_held) {
            out += "  result: could move earlier to "+TimeStampYmdHM(d.td_candidate)+" ("+days_str(d.td_candidate - d.td_old)
                   +"), less than the "+days_str(ms.config.earlier_min_seconds).substr(1)+" minimum for earlier moves, so it stays at "+TimeStampYmdHM(d.td_old)+"\n";
        } else if ((d.open_deps > 0) && (d.td_new == d.td_old)) {
            out += "  result: unchanged at "+TimeStampYmdHM(d.td_old)+"\n";
        } else if (d.open_deps > 0) {
            out += "  result: "+TimeStampYmdHM(d.td_old)+" -> "+TimeStampYmdHM(d.td_new)+" ("+days_str(d.td_new - d.td_old)+")"
                   +((d.td_new < d.td_old) ? ", earlier: check that all of its work has Nodes" : "")+"\n";
        } else {
            out += "  result: no open work, target date unchanged\n";
        }
    } else {
        out += "  result: "+node->get_tdproperty_str()+" target date unchanged";
        if (d.latest_node && (d.latest > d.td_old)) {
            out += "; AT RISK, open work until "+TimeStampYmdHM(d.latest)+" ("+days_str(d.latest - d.td_old)+")";
        }
        out += "\n";
    }
    FZOUT(out);
    return standard_exit_success("Milestone shown.");
}

int update_milestones() {
    Topic * topic = ms.graph().find_Topic_by_tag(ms.config.milestone_topic);
    if (!topic) {
        return standard_exit_error(exit_bad_config_value, "Milestone topic '"+ms.config.milestone_topic+"' not found.", __func__);
    }
    milestone_topic_id = topic->get_id();

    Milestone_map mmap;
    if (!ms.one_milestone.empty()) {
        return explain_one(mmap);
    }

    std::set<Node_ID_key> visiting;
    for (const auto & [nkey, node_ptr] : ms.graph().get_nodes()) {
        Node * node = node_ptr.get();
        if (node && node->is_active() && is_milestone(*node)) {
            compute(mmap, *node, visiting);
        }
    }

    targetdate_sorted_Nodes update_nodes;
    std::vector<const Milestone_data *> later, earlier, held, at_risk, no_work;
    for (const auto & [nkey, d] : mmap) {
        if (d.open_deps == 0) {
            no_work.push_back(&d);
            continue;
        }
        if (d.follows) {
            if (d.earlier_held) {
                held.push_back(&d);
            } else if (d.td_new != d.td_old) { // the thresholds were applied in compute()
                ((d.td_new > d.td_old) ? later : earlier).push_back(&d);
                update_nodes.emplace(d.td_new, d.node);
            }
        } else if (d.latest > d.td_old) {
            at_risk.push_back(&d);
        }
    }
    auto largest_change_first = [](const Milestone_data * a, const Milestone_data * b) {
        return std::labs(a->td_new - a->td_old) > std::labs(b->td_new - b->td_old);
    };
    std::sort(later.begin(), later.end(), largest_change_first);
    std::sort(earlier.begin(), earlier.end(), largest_change_first);
    std::sort(at_risk.begin(), at_risk.end(), [](const Milestone_data * a, const Milestone_data * b) {
        return (a->latest - a->td_old) > (b->latest - b->td_old);
    });

    time_t t_now = ActualTime();
    std::string report = "Milestone target dates from dependencies, "+TimeStampYmdHM(t_now)+(ms.dryrun ? " (dry run)" : "")+"\n";
    report += std::to_string(mmap.size())+" active Milestones checked.\n";

    auto moved_line = [](const Milestone_data * d) {
        return "  "+milestone_line(*d)+"  "+TimeStampYmdHM(d->td_old)+" -> "+TimeStampYmdHM(d->td_new)
               +" ("+days_str(d->td_new - d->td_old)+"), latest: "+d->latest_node->get_id_str()+"\n";
    };

    report += "\nMoved later ("+std::to_string(later.size())+"), largest change first:\n";
    for (const auto * d : later) report += moved_line(d);

    report += "\nMoved earlier ("+std::to_string(earlier.size())+"), largest change first. Check that all of their work has Nodes:\n";
    for (const auto * d : earlier) report += moved_line(d);

    std::string min_days = days_str(ms.config.earlier_min_seconds).substr(1); // without the sign
    report += "\nCould move earlier by less than "+min_days+", left as they are ("+std::to_string(held.size())+"):\n";
    for (const auto * d : held) {
        report += "  "+milestone_line(*d)+"  "+TimeStampYmdHM(d->td_old)+", could be "+TimeStampYmdHM(d->td_candidate)
                  +" ("+days_str(d->td_candidate - d->td_old)+"), latest: "+d->latest_node->get_id_str()+"\n";
    }

    report += "\nFixed or exact Milestones with open work scheduled later ("+std::to_string(at_risk.size())+"):\n";
    for (const auto * d : at_risk) {
        report += "  "+milestone_line(*d)+"  "+d->node->get_tdproperty_str()+" "+TimeStampYmdHM(d->td_old)
                  +", open work until "+TimeStampYmdHM(d->latest)+" ("+days_str(d->latest - d->td_old)+"), latest: "+d->latest_node->get_id_str()+"\n";
    }

    report += "\nMilestones without open work ("+std::to_string(no_work.size())+"), to close or to give work:\n";
    for (const auto * d : no_work) {
        report += "  "+milestone_line(*d)+"  "+d->node->get_tdproperty_str()+" "+TimeStampYmdHM(d->td_old)+"\n";
    }

    FZOUT(report);

    if (ms.dryrun) {
        return standard_exit_success("Dry run, nothing changed.");
    }

    if (!ms.config.report_file.empty()) {
        std::ofstream rf(ms.config.report_file);
        if (rf) {
            rf << report;
            rf.close();
            // Both the command line (user) and milestones-cgi.py (web server) write this file,
            // so make it writable for both. Only the file's owner can change this; errors are ignored.
            std::error_code ec;
            std::filesystem::permissions(ms.config.report_file,
                std::filesystem::perms::owner_read | std::filesystem::perms::owner_write |
                std::filesystem::perms::group_read | std::filesystem::perms::group_write |
                std::filesystem::perms::others_read | std::filesystem::perms::others_write,
                std::filesystem::perm_options::replace, ec);
        } else {
            ADDWARNING(__func__, "Unable to write report file "+ms.config.report_file);
        }
    }

    if (!update_nodes.empty()) {
        if (!request_batch_targetdates(update_nodes)) {
            return exit_general_error;
        }
    }

    return standard_exit_success("Milestone target dates updated ("+std::to_string(update_nodes.size())+").");
}

int main(int argc, char *argv[]) {
    ERRTRACE;

    ms.init_top(argc, argv);

    switch (ms.flowcontrol) {

    case flow_update: {
        return update_milestones();
    }

    default: {
        ms.print_usage();
    }

    }

    return standard.completed_ok();
}
