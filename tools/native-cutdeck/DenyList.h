// Auto-generated from cutdeck/deny.json by gen_deny_header.py. Do not edit by hand.
#pragma once
#include <algorithm>
#include <string>
#include <unordered_set>

namespace cutdeck_deny {
inline constexpr const char* kDenyJsonHash = "3c3fdac3acd64542";

inline std::string lowerAscii(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) {
        return (c >= 'A' && c <= 'Z') ? char(c - 'A' + 'a') : char(c);
    });
    return s;
}

inline const std::unordered_set<std::string>& denyIds() {
    static const std::unordered_set<std::string> kIds = {
        "cmd.caption.add.trackitem",
        "cmd.color.autotone",
        "cmd.colortools.delete.mask.or.selection",
        "cmd.edit.auditionmultitrack",
        "cmd.edit.editinaudition",
        "cmd.edit.editinphotoshop",
        "cmd.edit.keyboardshortcuts",
        "cmd.edit.preferences.agents",
        "cmd.edit.preferences.audio",
        "cmd.edit.preferences.audiohardware",
        "cmd.edit.preferences.autosaveundo",
        "cmd.edit.preferences.cloudmediadownloads",
        "cmd.edit.preferences.collaboration",
        "cmd.edit.preferences.color",
        "cmd.edit.preferences.controlsurface",
        "cmd.edit.preferences.general",
        "cmd.edit.preferences.labelcolors",
        "cmd.edit.preferences.media",
        "cmd.edit.preferences.mediaanalysis",
        "cmd.edit.preferences.mediacache",
        "cmd.edit.preferences.memory",
        "cmd.edit.preferences.playback",
        "cmd.edit.preferences.timeline",
        "cmd.edit.preferences.titler",
        "cmd.edit.preferences.trim",
        "cmd.edit.preferences.userinterface",
        "cmd.edit.preferences.uxpplugins",
        "cmd.edit.redo",
        "cmd.edit.rename.mask.or.selection",
        "cmd.effects.import.preset",
        "cmd.file.exit",
        "cmd.file.prproductionfolder.close",
        "cmd.file.prproductionfolder.open",
        "cmd.file.save",
        "cmd.file.saveall",
        "cmd.graphics.open.egp",
        "cmd.help.about",
        "cmd.help.applicationoptimizer",
        "cmd.help.contents",
        "cmd.help.keyboard",
        "cmd.help.learning",
        "cmd.help.registration",
        "cmd.help.reveallogsfolder",
        "cmd.help.support",
        "cmd.help.systemcompatibilityreport",
        "cmd.help.systeminfo",
        "cmd.help.updates",
        "cmd.help.uservoice",
        "cmd.help.welcome",
        "cmd.marker.style.ripplesequencemarkers",
        "cmd.mediabrowser.import",
        "cmd.mediabrowser.open",
        "cmd.mediabrowser.openinsourcemonitor",
        "cmd.monitor.closeclip",
        "cmd.monitor.guides",
        "cmd.monitor.lockguides",
        "cmd.monitor.output.zoom.10",
        "cmd.monitor.output.zoom.100",
        "cmd.monitor.output.zoom.150",
        "cmd.monitor.output.zoom.1600",
        "cmd.monitor.output.zoom.200",
        "cmd.monitor.output.zoom.25",
        "cmd.monitor.output.zoom.400",
        "cmd.monitor.output.zoom.50",
        "cmd.monitor.output.zoom.75",
        "cmd.monitor.output.zoom.800",
        "cmd.monitor.output.zoom.fit",
        "cmd.monitor.rulers",
        "cmd.monitor.snapping",
        "cmd.monitor.view.trimsession.rollback",
        "cmd.project.bin.new.smartbin",
        "cmd.project.contextmenu.new.smartbin",
        "cmd.project.item.open",
        "cmd.project.openinsource",
        "cmd.project.openintimeline",
        "cmd.project.sidenav.import",
        "cmd.project.wingtip.closeproject",
        "cmd.project.wingtip.new.smartbin",
        "cmd.project.wingtip.saveproject",
        "cmd.prproductionfolder.closeproject",
        "cmd.prproductionfolder.saveallprojects",
        "cmd.search.newsequencefromselection",
        "cmd.search.openinsourcemonitor",
        "cmd.search.openintimeline",
        "cmd.searchwindow.open",
        "cmd.sequence.close.gaps",
        "cmd.sequence.linkedselection",
        "cmd.sequence.newsequencefromselection",
        "cmd.timeline.caption.opentextpanel",
        "cmd.timeline.sequence.volumewaveformscaling",
        "cmd.timeline.voiceover.track.record",
        "cmd.track.backward",
        "cmd.track.bidirectional",
        "cmd.track.forward",
        "cmd.transport.record",
        "cmd.window.workspace.edit",
        "cmd.window.workspace.import",
        "cmd.window.workspace.new",
        "cmd.window.workspace.save",
        "menu.import.mru.placeholder",
        "menu.project.mru.placeholder",
        "menu.variations",
    };
    return kIds;
}

inline bool isDenied(const std::string& commandID, const std::string& commandName) {
    const std::string id = lowerAscii(commandID);
    if (denyIds().count(id)) return true;
    static const char* const kPrefixes[] = {
        "cmd.edit.preferences.",
        "cmd.file.new",
        "cmd.file.prproductionfolder.",
        "cmd.history.",
        "cmd.sequence.preview",
    };
    for (const char* p : kPrefixes) {
        if (id.rfind(p, 0) == 0) return true;
    }
    static const char* const kContains[] = {
        ".export",
        ".quit",
        "18smartselection",
        "25rangeselection",
        "add.to.mask.or.selection",
        "aeify",
        "agents",
        "assistant",
        "closeall",
        "consolidateduplicates",
        "credit",
        "deletevideopreviews",
        "deletewithoptions",
        "deleteworkareavideopreviews",
        "enhanceaudio",
        "enhancespeech",
        "export.",
        "exportcube",
        "exportlook",
        "file.close",
        "file.import",
        "file.open",
        "firefly",
        "genai",
        "generatecaptions",
        "generative",
        "genextend",
        "genvariations",
        "hslscript",
        "importfrom",
        "managepresets",
        "mcp",
        "openproduction",
        "openproject",
        "removeunused",
        "renderandreplace",
        "revert",
        "saveas",
        "saveastemplate",
        "savecopy",
        "settingsviewer",
        "sidenav.deletebin",
        "subtract.from.mask.or.selection",
        "transcribeasset",
        "transcript.generaterandom",
        "translat",
        "workspace.delete",
    };
    for (const char* c : kContains) {
        if (id.find(c) != std::string::npos) return true;
    }
    const std::string name = lowerAscii(commandName);
    static const char* const kSuffixes[] = {
        "...",
        "\xe2\x80\xa6",
    };
    for (const char* suf : kSuffixes) {
        const std::string s(suf);
        if (name.size() >= s.size() && name.compare(name.size() - s.size(), s.size(), s) == 0) return true;
    }
    return false;
}
}  // namespace cutdeck_deny
