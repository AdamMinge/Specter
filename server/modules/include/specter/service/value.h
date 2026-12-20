#ifndef SPECTER_SERVICE_VALUE_H
#define SPECTER_SERVICE_VALUE_H

/* ----------------------------------- Proto -------------------------------- */
#include <google/protobuf/struct.pb.h>
/* ------------------------------------ Qt ---------------------------------- */
#include <QMetaType>
#include <QVariant>
/* -------------------------------------------------------------------------- */

// Qt's values as the protocol carries them, and back. GUI thread.
//
// Numbers, texts, truth values and lists are what they are. Other types are a struct with the type's name under "type":
//
//   QRect, QRectF          x, y, width, height         QPoint, QPointF   x, y
//   QSize, QSizeF          width, height               QLine, QLineF     x1, y1, x2, y2
//   QMargins, QMarginsF    left, top, right, bottom    QColor            rgba ("#ff336699")
//   QDate, QTime, QDateTime   iso                      QFont             family, size, bold, italic, …
//   QPalette               active, inactive, disabled: each a struct of the roles' colors ("Window")
//   QSizePolicy            horizontal, vertical ("Expanding"), horizontal_stretch, vertical_stretch
//   QKeySequence, QUrl and others that have a text     text
//   enums and flags        keys ("AlignLeft|AlignTop"), value (33)
//   objects                name, id                    Q_GADGETs         their properties
//
// A whole number that a double cannot hold, beyond 2^53, is a text.
//
// What has no such form is an empty value. The way back takes all of these, and for an enum also its keys or number alone.
// It changes nothing silently: a number that the wanted type cannot hold is refused.
namespace specter
{

    [[nodiscard]] google::protobuf::Value convertIntoValue(const QVariant &variant);

    // As the value says it itself: a struct without a known type is a map.
    [[nodiscard]] QVariant convertIntoVariant(const google::protobuf::Value &value);

    // As `target`; invalid when it cannot be one. `current`: the value it replaces. Fonts, palettes, size policies and gadgets
    // keep what the new one does not say.
    [[nodiscard]] QVariant convertIntoVariant(
        const google::protobuf::Value &value, QMetaType target, const QVariant &current = {});

} // namespace specter

#endif // SPECTER_SERVICE_VALUE_H
