#ifndef SPECTER_RECORD_EVENT_H
#define SPECTER_RECORD_EVENT_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QLatin1String>
#include <QString>
#include <QVariantMap>
/* -------------------------------------------------------------------------- */

namespace specter
{

    struct ObjectRef
    {
        QString query;
        QVariantMap context;
    };

    struct RecordedEvent
    {
        quint64 seq = 0;
        qint64 tMs = 0;
        QString action;
        ObjectRef object;
        QVariantMap args;
        bool raw = false;
    };

    // Action vocabulary. Mirrors KNOWN_ACTIONS in client specter/record/actions.py.
    namespace actions
    {
        inline constexpr QLatin1String Click{"click"};
        inline constexpr QLatin1String SetChecked{"setChecked"};
        inline constexpr QLatin1String SetCurrentIndex{"setCurrentIndex"};
        inline constexpr QLatin1String SetValue{"setValue"};
        inline constexpr QLatin1String SetText{"setText"};
        inline constexpr QLatin1String SetSelection{"setSelection"};
        inline constexpr QLatin1String SetDateTime{"setDateTime"};
        inline constexpr QLatin1String PressReturn{"pressReturn"};
        inline constexpr QLatin1String Trigger{"trigger"};
        inline constexpr QLatin1String SelectItem{"selectItem"};
        inline constexpr QLatin1String EditItem{"editItem"};
        inline constexpr QLatin1String CheckItem{"checkItem"};
        inline constexpr QLatin1String ExpandItem{"expandItem"};
        inline constexpr QLatin1String CollapseItem{"collapseItem"};
        inline constexpr QLatin1String DoubleClickItem{"doubleClickItem"};
        inline constexpr QLatin1String ClickHeader{"clickHeader"};
        inline constexpr QLatin1String DoubleClickHeader{"doubleClickHeader"};
        inline constexpr QLatin1String ResizeSection{"resizeSection"};
        inline constexpr QLatin1String MoveSection{"moveSection"};
        inline constexpr QLatin1String ClickGraphicsItem{"clickGraphicsItem"};
        inline constexpr QLatin1String DoubleClickGraphicsItem{"doubleClickGraphicsItem"};
        inline constexpr QLatin1String DragGraphicsItem{"dragGraphicsItem"};
        inline constexpr QLatin1String CloseTab{"closeTab"};
        inline constexpr QLatin1String MoveTab{"moveTab"};
        inline constexpr QLatin1String MoveSplitter{"moveSplitter"};
        inline constexpr QLatin1String DragDrop{"dragDrop"};
        inline constexpr QLatin1String OpenContextMenu{"openContextMenu"};
        inline constexpr QLatin1String SetWindowState{"setWindowState"};
        inline constexpr QLatin1String CloseWindow{"closeWindow"};
        // Raw input (recorded) and its client-normalised forms (replay only).
        inline constexpr QLatin1String MousePress{"mousePress"};
        inline constexpr QLatin1String MouseRelease{"mouseRelease"};
        inline constexpr QLatin1String MouseMove{"mouseMove"};
        inline constexpr QLatin1String MouseDoubleClick{"mouseDoubleClick"};
        inline constexpr QLatin1String MouseClick{"mouseClick"};
        inline constexpr QLatin1String Drag{"drag"};
        inline constexpr QLatin1String Wheel{"wheel"};
        inline constexpr QLatin1String KeyPress{"keyPress"};
        inline constexpr QLatin1String KeyRelease{"keyRelease"};
        inline constexpr QLatin1String KeyClick{"keyClick"};
        inline constexpr QLatin1String TypeText{"typeText"};
        // Recorder meta events.
        inline constexpr QLatin1String Error{"error"};
        inline constexpr QLatin1String Dropped{"dropped"};
    } // namespace actions

} // namespace specter

#endif // SPECTER_RECORD_EVENT_H
