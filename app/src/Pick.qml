import QtQuick
import QtQuick.Controls.Basic

// A list to choose from: `options` are { value, label }.
ComboBox {
    id: root

    property var options: []
    property var current
    readonly property bool takesReturn: true
    signal chosen(var value)

    model: options
    textRole: "label"
    valueRole: "value"
    currentIndex: Math.max(0, options.findIndex(function(o) { return o.value === root.current }))
    onActivated: function(index) { chosen(options[index].value) }
    // Picking moves currentIndex by hand, and it has to follow `current` again.
    onCurrentChanged: currentIndex = Math.max(0, options.findIndex(function(o) { return o.value === root.current }))
    onOptionsChanged: currentIndex = Math.max(0, options.findIndex(function(o) { return o.value === root.current }))

    focusPolicy: Qt.TabFocus
    hoverEnabled: true
    opacity: enabled ? 1 : 0.5
    leftPadding: 10
    rightPadding: 30
    topPadding: 7
    bottomPadding: 7

    contentItem: Txt {
        text: root.displayText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    indicator: Txt {
        x: root.mirrored ? 10 : root.width - width - 10
        anchors.verticalCenter: parent.verticalCenter
        text: "󰅀"
        dim: true
    }
    background: Rectangle {
        implicitWidth: 150
        radius: theme.radius
        color: root.hovered ? Qt.alpha(theme.foreground, 0.1) : Qt.alpha(theme.foreground, 0.05)
        border.width: root.visualFocus ? 2 : 1
        border.color: root.visualFocus || root.popup.visible ? theme.accent : Qt.alpha(theme.foreground, 0.3)
    }
    delegate: ItemDelegate {
        id: line
        required property var modelData
        required property int index
        width: ListView.view.width
        highlighted: root.highlightedIndex === index
        leftPadding: 10
        rightPadding: 10
        topPadding: 6
        bottomPadding: 6
        contentItem: Txt {
            text: line.modelData.label
            elide: Text.ElideRight
            font.bold: root.currentIndex === line.index
        }
        background: Rectangle { color: line.highlighted ? theme.colors.selection : "transparent" }
    }
    popup: Popup {
        y: root.height + 2
        width: Math.max(root.width, 220)
        implicitHeight: Math.min(contentItem.implicitHeight + 2, 360)
        padding: 1
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: Bar {}
        }
        background: Rectangle {
            color: theme.background
            radius: theme.radius
            border.color: Qt.alpha(theme.foreground, 0.4)
        }
    }
}
