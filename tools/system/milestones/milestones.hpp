// Copyright 2026 Randal A. Koene
// License TBD

/**
 * milestones: let Milestone target dates follow their dependencies.
 *
 * Versioning is based on https://semver.org/ and the C++ header defines __MILESTONES_HPP.
 */

#ifndef __MILESTONES_HPP
#include "version.hpp"
#define __MILESTONES_HPP (__VERSION_HPP)

// std
#include <map>
#include <set>
#include <vector>

// core
#include "config.hpp"
#include "standard.hpp"
#include "Graphtypes.hpp"
#include "Graphmodify.hpp"

using namespace fz;

enum flow_options {
    flow_unknown = 0,   ///< no recognized request
    flow_update = 1,    ///< request: set Milestone target dates from their dependencies
    flow_NUMoptions
};

class ms_configurable: public configurable {
public:
    ms_configurable(formalizer_standard_program & fsp): configurable("milestones", fsp) {}
    bool set_parameter(const std::string & parlabel, const std::string & parvalue);

    std::string milestone_topic = "roadmap";  ///< Topic tag that marks a Node as a Milestone (as in nodeboard, topic 79).
    time_t offset_seconds = 0;                ///< Added to the latest dependency target date.
    time_t min_change_seconds = 60;           ///< Smaller changes are not written.
    time_t earlier_min_seconds = 7*86400;     ///< A Milestone moves earlier only by at least this much (avoids week-to-week jitter).
    std::string report_file = "/var/www/webdata/formalizer/milestones-report.txt"; ///< Empty: no report file.
};

/// What was found for one active Milestone.
struct Milestone_data {
    Node * node = nullptr;
    bool follows = false;           ///< variable or unspecified, not repeating: its target date follows its dependencies
    time_t td_old = RTt_unspecified;
    time_t td_new = RTt_unspecified; ///< Set only when it follows and has open work: the date it gets (td_old if no change).
    time_t td_candidate = RTt_unspecified; ///< Latest open work date (+offset) before the change thresholds are applied.
    bool earlier_held = false;       ///< It could move earlier, but by less than earlier_min_seconds, so it stays.
    time_t latest = RTt_unspecified; ///< Latest target date among open work (RTt_unspecified if none).
    Node * latest_node = nullptr;
    unsigned int open_deps = 0;
    bool done = false;              ///< computed (memoization)
};

struct milestones: public formalizer_standard_program {
protected:
    std::string segname;
    unsigned long segsize = 0;
    Graph_modifications * graphmod_ptr = nullptr;

public:
    ms_configurable config;

    flow_options flowcontrol = flow_unknown;

    Graph * graph_ptr = nullptr;

    bool dryrun = false;
    std::string one_milestone; ///< With -n: show the computation for this Milestone only (no changes).

    milestones();

    virtual void usage_hook();

    virtual bool options_hook(char c, std::string cargs);

    void init_top(int argc, char *argv[]);

    Graph & graph();

    void prepare_Graphmod_shared_memory(unsigned long _segsize);

    Graph_modifications & graphmod();

    std::string get_segname() { return segname; }
};

extern milestones ms;

#endif // __MILESTONES_HPP
