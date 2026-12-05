// Copyright 20240418 Randal A. Koene
// License TBD

/**
 * Log data gathering, inspection, analysis tool
 * 
 * This tool is used to parse the Log to gather information within
 * it, to inspect its integrity, and to analyze data.
 * 
 * For more about this, see ./README.md.
 */

#define FORMALIZER_MODULE_ID "Formalizer:Log:Integrity"

// std
//#include <iostream>
#include <map>

// core
#include "error.hpp"
#include "standard.hpp"
#include "general.hpp"
/* (uncomment to communicate with Graph server)
#include "tcpclient.hpp"
*/
#include "Logtypes.hpp"
#include "Loginfo.hpp"

// local
#include "version.hpp"
#include "fzlogdata.hpp"
#include "render.hpp"


using namespace fz;

/// The local class derived from `formalizer_standard_program`.
fzlogdata fzld;

/**
 * For `add_option_args`, add command line option identifiers as expected by `optarg()`.
 * For `add_usage_top`, add command line option usage format specifiers.
 */
fzlogdata::fzlogdata() : formalizer_standard_program(false), config(*this), ga(*this, add_option_args, add_usage_top) {
    add_option_args += "ITF:o:C:";
    add_usage_top += " [-I|-T] [-C <csv-log-chunks-list>] [-F <raw|txt|html|json>] [-o <outputfile>]";
    usage_head.push_back(
        "Log data gathering, inspection, analysis tool.\n"
        "This tool is used to parse the Log to gather information within\n"
        "it, to inspect its integrity, and to analyze data.\n"
    );
    //usage_tail.push_back("Extra usage information.\n");
}

/**
 * Add FZOUT statements for each line of the usage info to print as
 * help for program specific command line options.
 */
void fzlogdata::usage_hook() {
    ga.usage_hook();
    FZOUT("    -I collect possible integrity issues in Log.\n"
          "    -T timeline of Log coverage: time logged and chunks started on\n"
          "       each day of the whole Log (html page, or json for -F json/raw/txt).\n"
          "    -C get time data for every Log chunk in the list.\n"
          "    -F format of most recent Log data:\n"
          "       raw, txt, json, html (default)\n"
          "    -o write rendered Log data to <outputfile> (default=STDOUT)\n"
    );
}

const std::map<std::string, data_format> format_keywords = {
    { "raw", data_format_raw },
    { "txt", data_format_txt },
    { "json", data_format_json },
    { "html", data_format_html },
};

// This will create a sorted set of Log chunk IDs.
std::set<Log_chunk_ID_key> get_chunk_keys(std::string& csv_list) {
    std::vector<std::string> key_strings = split(csv_list, ',');
    std::set<Log_chunk_ID_key> keys;
    for (auto& keystr : key_strings) if (!keystr.empty()) {
        keys.insert(Log_chunk_ID_key(keystr));
    }
    return keys;
}

/**
 * Handler for command line options that are defined in the derived class
 * as options specific to the program.
 * 
 * Include case statements for each option. Typical handlers do things such
 * as collecting parameter values from `cargs` or setting `flowcontrol` choices.
 * 
 * @param c is the character that identifies a specific option.
 * @param cargs is the optional parameter value provided for the option.
 */
bool fzlogdata::options_hook(char c, std::string cargs) {
    if (ga.options_hook(c,cargs)) return true;

    switch (c) {

    case 'I': {
        flowcontrol = flow_integrity_issues;
        return true;
    }

    case 'T': {
        flowcontrol = flow_timeline;
        return true;
    }

    case 'C': {
        chunk_keys = get_chunk_keys(cargs);
        flowcontrol = flow_chunk_time_data;
        return true;
    }

    case 'F': {
        auto it = format_keywords.find(cargs);
        if (it == format_keywords.end()) {
            fzld.format = data_format_html;
        } else {
            fzld.format = it->second;
        }
        return true;
    }

    case 'o': {
        config.dest = cargs;
        return true;
    }

    }

    return false;
}


/// Configure configurable parameters.
bool fzld_configurable::set_parameter(const std::string & parlabel, const std::string & parvalue) {
    CONFIG_TEST_AND_SET_PAR(dest, "outputfile", parlabel, parvalue);
    CONFIG_TEST_AND_SET_PAR(verylargechunk_hours, "verylargechunk_hours", parlabel, std::atoi(parvalue.c_str()));
    //CONFIG_TEST_AND_SET_PAR(example_par, "examplepar", parlabel, parvalue);
    //CONFIG_TEST_AND_SET_FLAG(example_flagenablefunc, example_flagdisablefunc, "exampleflag", parlabel, parvalue);
    CONFIG_PAR_NOT_FOUND(parlabel);
}


/**
 * Initialize configuration parameters.
 * Call this at the top of main().
 * 
 * @param argc command line parameters count forwarded from main().
 * @param argv command line parameters array forwarded from main().
 */
void fzlogdata::init_top(int argc, char *argv[]) {
    ERRTRACE;

    // *** add any initialization here that has to happen before standard initialization
    init(argc, argv,version(),FORMALIZER_MODULE_ID,FORMALIZER_BASE_OUT_OSTREAM_PTR,FORMALIZER_BASE_ERR_OSTREAM_PTR);
    // *** add any initialization here that has to happen once in main(), for the derived class
}

Graph & fzlogdata::graph() {
    ERRTRACE;
    if (!graphmemman.get_Graph(graph_ptr)) {
        standard_exit_error(exit_resident_graph_missing, "Memory resident Graph not found.", __func__);
    }
    return *graph_ptr;
}

bool fzlogdata::get_Log_interval() {

    edata.log_ptr = ga.request_Log_excerpt(filter);

    if (!edata.log_ptr) {
        standard_error("Missing Log excerpt.", __func__);
        return false;
    }

    VERYVERBOSEOUT("\nfound:\n");
    VERYVERBOSEOUT("  chunks : "+std::to_string(edata.log_ptr->num_Chunks())+'\n');
    VERYVERBOSEOUT("  entries: "+std::to_string(edata.log_ptr->num_Entries())+"\n\n");

    // *** Should we call log.setup_Chain_nodeprevnext() ?

    // if (show_total_time_applied) {
    //     total_minutes_applied = Chunks_total_minutes(edata.log_ptr->get_Chunks());
    // }

    return true;
}

/**
 * Use the LogIssues class (in Loginfo.hpp) to collect
 * information about possible issues in the Log.
 * This is an integrity test.
 */
bool fzlogdata::collect_LogIssues() {
    // Load the entire Log into memory.
    log = ga.request_Log_copy();
    if (!log) {
        return standard_error("Loading of complete Log failed.", __func__);
    }

    // Use the LogIssues class to inspect the Log.
    LogIssues logissues(*(log.get()));

    logissues.collect_all_issues(graph(), config.verylargechunk_hours*3600);

    return render_integrity_issues(logissues);
}

struct day_tally {
    time_t seconds = 0;     ///< Logged time that falls within the day.
    unsigned int chunks = 0; ///< Log chunks that began on the day.
};

/**
 * Add the time from t_start to t_end to the days it falls in, split at
 * local midnight.
 */
void add_logged_time(std::map<std::string, day_tally> & days, time_t t_start, time_t t_end) {
    time_t t = t_start;
    while (t < t_end) {
        time_t t_nextday = time_add_day(day_start_time(t), 1);
        if (t_nextday <= t) { // Guard against a stuck loop (should not happen).
            t_nextday = t + 86400;
        }
        time_t t_segend = (t_end < t_nextday) ? t_end : t_nextday;
        days[DateStampYmd(t)].seconds += (t_segend - t);
        t = t_segend;
    }
}

/**
 * Load all Log chunks (without entries) and tally, for each local calendar
 * day, how much logged time falls in it and how many chunks began on it.
 * The result is rendered as a JSON object (or an HTML page that embeds it).
 * 
 * - An open newest chunk counts until now.
 * - Other unclosed chunks, and chunks that close before they open, count
 *   as chunks started but add no time.
 * - Close times in the future are capped at now.
 */
bool fzlogdata::collect_Log_timeline() {
    Log_filter allchunks;
    allchunks.chunks_only = true;
    log = ga.request_Log_excerpt(allchunks);
    if (!log) {
        return standard_error("Loading of Log chunks failed.", __func__);
    }

    time_t t_now = ActualTime();
    std::map<std::string, day_tally> days;
    unsigned long unclosed = 0;
    unsigned long inverted = 0;

    auto & chunks = log->get_Chunks();
    for (auto it = chunks.begin(); it != chunks.end(); ++it) {
        const Log_chunk * chunk = it->second.get();
        if (!chunk) continue;

        time_t t_open = chunk->get_open_time();
        days[DateStampYmd(t_open)].chunks++;

        time_t t_close = chunk->get_close_time();
        if (chunk->is_open()) {
            if (std::next(it) != chunks.end()) {
                unclosed++;
                continue;
            }
            t_close = t_now;
        }
        if (t_close > t_now) {
            t_close = t_now;
        }
        if (t_close < t_open) {
            inverted++;
            continue;
        }
        add_logged_time(days, t_open, t_close);
    }

    std::string json;
    json.reserve(64 + days.size()*24);
    json += "{\"generated\":\"" + TimeStampYmdHM(t_now) + '"';
    json += ",\"oldest\":\"" + (log->num_Chunks() > 0 ? TimeStampYmdHM(log->oldest_chunk_t()) : std::string("")) + '"';
    json += ",\"newest\":\"" + (log->num_Chunks() > 0 ? TimeStampYmdHM(log->newest_chunk_t()) : std::string("")) + '"';
    json += ",\"num_chunks\":" + std::to_string(log->num_Chunks());
    json += ",\"unclosed\":" + std::to_string(unclosed);
    json += ",\"inverted\":" + std::to_string(inverted);
    json += ",\"days\":[";
    bool first = true;
    for (const auto & [daystamp, tally] : days) {
        if (!first) json += ',';
        first = false;
        // [ "YYYYmmdd", minutes logged, chunks started ]
        json += "[\"" + daystamp + "\"," + std::to_string((tally.seconds + 30) / 60) + ',' + std::to_string(tally.chunks) + ']';
    }
    json += "]}\n";

    return render_Log_timeline(json);
}

bool Log_timeline() {
    if (!fzld.collect_Log_timeline()) {
        return standard_error("Failed collect_Log_timeline.", __func__);
    }
    return true;
}

bool integrity_issues() {
    if (!fzld.collect_LogIssues()) {
        return standard_error("Failed collect_LogIssues.", __func__);
    }
    return true;
}

bool log_chunks_time_data() {
    // Make a filter and get the Log interval between smallest and largest.
    fzld.filter.t_from = fzld.chunk_keys.begin()->get_epoch_time();
    auto last = fzld.chunk_keys.end();
    last--;
    fzld.filter.t_to = last->get_epoch_time();
    if (!fzld.get_Log_interval()) {
        return false;
    }
    // Render data for only those requested.
    return render_Log_time_data();
}

int main(int argc, char *argv[]) {
    ERRTRACE;

    fzld.init_top(argc, argv);

    switch (fzld.flowcontrol) {

    case flow_integrity_issues: {
        return standard_exit(integrity_issues(), "Log integrity issues collected.\n", exit_file_error, "Unable to collect Log integrity issues", __func__);
    }

    case flow_timeline: {
        return standard_exit(Log_timeline(), "Log timeline collected.\n", exit_file_error, "Unable to collect Log timeline", __func__);
    }

    case flow_chunk_time_data: {
        return standard_exit(log_chunks_time_data(), "Time data of log chunks collected.\n", exit_file_error, "Unable to collect time data of log chunks", __func__);
    }

    default: {
        fzld.print_usage();
    }

    }

    return standard.completed_ok();
}
