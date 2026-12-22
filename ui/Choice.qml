import QtQuick
import qs.Ui

// The kit's dropdown sets its own value when used, which would cut it loose
// from the draft. `current` stays bound, whoever changes it.
Dropdown {
  id: root
  property string current: ""
  showLabel: false
  onCurrentChanged: value = current
  Component.onCompleted: value = current
}
