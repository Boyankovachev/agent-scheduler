import QtQuick

// Names, prompts and paths come from outside, so no text is ever read as markup.
Text {
    property bool dim: false
    textFormat: Text.PlainText
    // Said outright, or a Latin name sits on the wrong side of an Arabic window.
    horizontalAlignment: Text.AlignLeft
    color: dim ? Qt.alpha(theme.foreground, 0.62) : theme.foreground
    font.family: "monospace"
    font.pixelSize: theme.textSize + 1
}
