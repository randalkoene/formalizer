// Copyright 2026 Randal A. Koene
// License TBD

/**
 * utdorder: suggest an order for a to-do stack of Nodes (e.g. WORK UTD Nodes).
 *
 * Versioning is based on https://semver.org/ and the C++ header defines __UTDORDER_HPP.
 */

#ifndef __UTDORDER_HPP
#include "version.hpp"
#define __UTDORDER_HPP (__VERSION_HPP)

// core
#include "config.hpp"
#include "standard.hpp"
#include "Graphtypes.hpp"

using namespace fz;

enum flow_options {
    flow_unknown = 0,   ///< no recognized request
    flow_suggest = 1,   ///< request: suggest an order for the Nodes in a Named Node List
    flow_NUMoptions
};

class uo_configurable: public configurable {
public:
    uo_configurable(formalizer_standard_program & fsp): configurable("utdorder", fsp) {}
    bool set_parameter(const std::string & parlabel, const std::string & parvalue);

    time_t horizon_seconds = 14*86400;     ///< A fixed or exact superior due within this time makes a Node urgent.
    unsigned int superior_depth = 4;       ///< How many levels of superiors to look up for that.
    std::string team_nnl_prefix = "team-"; ///< Named Node Lists of team members start with this ...
    std::string team_nnl_exclude = "team-alumni"; ///< ... except this one.
};

struct utdorder: public formalizer_standard_program {
    uo_configurable config;

    flow_options flowcontrol = flow_unknown;

    Graph * graph_ptr = nullptr;

    std::string nnl_name;  ///< The Named Node List with the Nodes to order.
    bool json = false;     ///< JSON output (for the web page) instead of text.

    utdorder();

    virtual void usage_hook();

    virtual bool options_hook(char c, std::string cargs);

    void init_top(int argc, char *argv[]);

    Graph & graph();
};

extern utdorder uo;

#endif // __UTDORDER_HPP
