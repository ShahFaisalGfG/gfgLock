// qmllint disable unqualified
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The recovery key, shown once: after a vault is created, and after a recovery replaces the key
// that was used. Finish stays off until the user says they saved it, and Esc or a click outside
// doesn't close it, so the key can't be skipped by accident.
AppDialog {
    id: dialog

    property string vaultId: ""
    property string vaultName: ""
    property string key: ""
    property string savedPath: ""

    function show(id, name, text) {
        dialog.vaultId = id
        dialog.vaultName = name
        dialog.key = text
        dialog.savedPath = ""
        savedBox.checked = false
        dialog.open()
    }

    title: "Save the recovery key for " + dialog.vaultName
    closePolicy: Popup.NoAutoClose
    width: Math.min(parent ? parent.width - 2 * Theme.spaceXl : 600, 600)
    footer: DialogFooter {
        Item { Layout.fillWidth: true }
        AppButton {
            kind: "primary"
            text: "Finish"
            enabled: savedBox.checked
            onClicked: {
                vaultsController.finishRecoveryKey(dialog.vaultId)
                dialog.key = ""
                dialog.close()
            }
        }
    }

    ColumnLayout {
        width: parent.width
        spacing: Theme.spaceMd

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: "If you ever forget the vault's password, this key is the only way back in. It is shown once."
            font.family: Theme.fontFamily
            font.pixelSize: Theme.fontBody
            color: Theme.text
            wrapMode: Text.WordWrap
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: keyText.implicitHeight + 2 * Theme.spaceMd
            radius: Theme.radius
            color: Theme.surfaceAlt
            border.width: 1
            border.color: Theme.border

            Text {
                id: keyText
                anchors.fill: parent
                anchors.margins: Theme.spaceMd
                textFormat: Text.PlainText
                text: dialog.key
                font.family: Theme.fontFamilyFixed
                font.pixelSize: Theme.fontSubtitle
                font.letterSpacing: 1
                color: Theme.text
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                Accessible.role: Accessible.StaticText
                Accessible.name: "Recovery key " + dialog.key.split("").join(" ")
            }
        }

        RowLayout {
            spacing: Theme.spaceSm
            AppButton {
                kind: "primary"
                text: "Save recovery key"
                iconName: "save"
                toolTipText: "Save it as a text file in Documents and show it in " + appController.fileManager
                onClicked: dialog.savedPath = vaultsController.saveRecoveryKey(dialog.vaultId)
            }
            AppButton {
                text: "Copy"
                iconName: "copy"
                toolTipText: "Copy the key, to paste into a password manager"
                onClicked: vaultsController.copyRecoveryKey(dialog.vaultId)
            }
            AppButton {
                text: "Print"
                iconName: "print"
                toolTipText: "Save it in Documents and print that page"
                onClicked: vaultsController.printRecoveryKey(dialog.vaultId)
            }
        }

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            visible: dialog.savedPath.length > 0
            text: "Saved as " + dialog.savedPath
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.success
            wrapMode: Text.WrapAnywhere
        }

        Text {
            textFormat: Text.PlainText
            Layout.fillWidth: true
            text: "Anyone with this key can open the vault. Keep a copy off this PC: print it, or move it to a USB drive "
                + "or your password manager."
                + (vaultsController.documentsSynced(dialog.vaultId) ? " Your Documents folder syncs with OneDrive, so a saved key goes there too." : "")
            font.family: Theme.fontFamilySmall
            font.pixelSize: Theme.fontCaption
            color: Theme.textMuted
            wrapMode: Text.WordWrap
        }

        AppCheckBox {
            id: savedBox
            text: "I have saved my recovery key"
        }
    }
}
