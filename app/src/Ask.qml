import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// A question before something is lost. Closing it any other way than with its
// button loses nothing.
Popup {
    id: root
    property string question
    property string yes
    signal accepted()

    anchors.centerIn: Overlay.overlay
    modal: true
    focus: true
    padding: 22
    onOpened: no.forceActiveFocus(Qt.TabFocusReason)
    background: Rectangle { color: theme.background; radius: theme.radius; border.color: Qt.alpha(theme.foreground, 0.4) }
    contentItem: ColumnLayout {
        spacing: 20
        LayoutMirroring.enabled: win.rightToLeft
        LayoutMirroring.childrenInherit: true
        Txt { Layout.preferredWidth: 400; text: root.question; wrapMode: Text.Wrap }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: 8
            Btn { id: no; text: qsTr("Cancel"); onClicked: root.close(); KeyNavigation.right: yes; KeyNavigation.tab: yes }
            Btn { id: yes; objectName: "yes"; text: root.yes; tint: theme.colors.red; onClicked: { root.close(); root.accepted() } KeyNavigation.left: no; KeyNavigation.tab: no }
        }
    }
}
