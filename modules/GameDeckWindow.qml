pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Io

Variants {
    id: windowVariants

    // Optional explicit monitor name or model filter (e.g. ["DP-3", "arzopa"]). Leave empty for auto-detection.
    property var screenFilter: []

    // Screen selection: matches screenFilter if set, otherwise auto-detects a portrait or secondary monitor
    model: {
        const screens = Quickshell.screens;
        if (screens.length <= 1) return screens;
        if (screenFilter.length > 0) {
            const filters = screenFilter.map(f => String(f).toLowerCase());
            const target = screens.filter(s =>
                filters.some(f =>
                    (s.name && s.name.toLowerCase() === f) ||
                    (s.model && s.model.toLowerCase().includes(f))
                )
            );
            if (target.length > 0) return target;
        }
        // Fallback: prefer any portrait monitor, otherwise the last secondary screen
        const portrait = screens.filter(s => s.height > s.width);
        if (portrait.length > 0) return portrait;
        return [screens[screens.length - 1]];
    }

    PanelWindow {
        id: win

        required property ShellScreen modelData
        screen: modelData

        WlrLayershell.exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

        anchors.top: true
        anchors.bottom: true
        anchors.left: true
        anchors.right: true

        color: "transparent"

        visible: deck.gameActive && !deck.isClosed

        mask: (!deck.gameActive || deck.isClosed) ? emptyRegion : (deck.isMinimized ? chipRegion : null)

        Region {
            id: emptyRegion
            width: 0
            height: 0
        }

        Region {
            id: chipRegion
            x: win.width - 320
            y: 15
            width: 310
            height: 50
        }

        GameDeck {
            id: deck
            screen: win.modelData
            anchors.fill: parent
        }
    }
}
