/* ----------------------------------- Local -------------------------------- */
#include "specter/input/window.h"
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractSlider>
#include <QDateTimeEdit>
#include <QDoubleSpinBox>
#include <QPointer>
#include <QScrollBar>
#include <QSpinBox>
#if QT_VERSION >= QT_VERSION_CHECK(6, 7, 0)
#include <QTimeZone>
#endif
/* --------------------------------- Standard ------------------------------- */
#include <cmath>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Why this number cannot be set, or nothing. A box would take the nearest one it has without a word.
        QString whyNot(const QVariant &value, double minimum, double maximum, int decimals = 0)
        {
            bool isNumber = false;
            const double number = value.toDouble(&isNumber);
            if (!isNumber)
                return QStringLiteral("'%1' is not a number").arg(value.toString());
            if (decimals == 0 && number != std::round(number))
                return QStringLiteral("%1 is not a whole number").arg(number);
            const double rounding = decimals == 0 ? 0 : 0.5 * std::pow(10.0, -decimals);
            if (number < minimum - rounding || number > maximum + rounding)
                return QStringLiteral("%1 is not within %2 and %3").arg(number).arg(minimum).arg(maximum);
            return {};
        }

        // The same for a date and time; a date edit only has the date, and a time edit the time.
        QString whyNot(const QDateTime &wanted, const QDateTimeEdit *edit)
        {
            const bool within =
                qobject_cast<const QDateEdit *>(edit)
                    ? wanted.date() >= edit->minimumDate() && wanted.date() <= edit->maximumDate()
                : qobject_cast<const QTimeEdit *>(edit)
                    ? wanted.time() >= edit->minimumTime() && wanted.time() <= edit->maximumTime()
                    : wanted >= edit->minimumDateTime() && wanted <= edit->maximumDateTime();
            return within ? QString()
                          : QStringLiteral("%1 is not within %2 and %3")
                                .arg(edit->locale().toString(wanted, edit->displayFormat()),
                                     edit->locale().toString(edit->minimumDateTime(), edit->displayFormat()),
                                     edit->locale().toString(edit->maximumDateTime(), edit->displayFormat()));
        }

        // What spin boxes, date and time edits have in common: they get the focus, and end their editing when it goes.
        class SpinBoxReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *box = qobject_cast<QAbstractSpinBox *>(widget);
                const bool set = sets(box, action);
                if (!set && action != actions::PressReturn)
                    return ReplayOutcome::unsupported();
                if (set && box->isReadOnly())
                    return ReplayOutcome::fail(QStringLiteral("spin box is read-only"));
                if (!set)
                    return replay::pressReturn(box);
                QPointer<QAbstractSpinBox> guard(box);
                replay::giveFocus(box);
                return guard ? change(box, args.value("value")) : ReplayOutcome::ok();
            }

        private:
            static bool sets(const QAbstractSpinBox *box, const QString &action)
            {
                if (qobject_cast<const QDateTimeEdit *>(box))
                    return action == actions::SetDateTime;
                return action == actions::SetValue
                       && (qobject_cast<const QSpinBox *>(box) || qobject_cast<const QDoubleSpinBox *>(box));
            }

            static ReplayOutcome change(QAbstractSpinBox *box, const QVariant &value)
            {
                QString why;
                if (auto *whole = qobject_cast<QSpinBox *>(box))
                {
                    if (why = whyNot(value, whole->minimum(), whole->maximum()); why.isEmpty())
                        whole->setValue(value.toInt());
                }
                else if (auto *fraction = qobject_cast<QDoubleSpinBox *>(box))
                {
                    if (why = whyNot(value, fraction->minimum(), fraction->maximum(), qMax(1, fraction->decimals()));
                        why.isEmpty())
                        fraction->setValue(value.toDouble());
                }
                else if (auto *moment = qobject_cast<QDateTimeEdit *>(box))
                {
                    auto wanted = QDateTime::fromString(value.toString(), Qt::ISODateWithMs);
                    if (!wanted.isValid())
                        return ReplayOutcome::fail(QStringLiteral("invalid date/time"));
                    // Without a UTC offset it is the time on the wall where the editor is: it may use UTC, as
                    // QDateEdit(QDate) does, which would shift the date.
                    if (wanted.timeSpec() == Qt::LocalTime)
                    {
#if QT_VERSION >= QT_VERSION_CHECK(6, 7, 0)
                        wanted = QDateTime(wanted.date(), wanted.time(), moment->timeZone());
#else
                        wanted = QDateTime(wanted.date(), wanted.time(), moment->timeSpec());
#endif
                    }
                    if (why = whyNot(wanted, moment); why.isEmpty())
                        moment->setDateTime(wanted);
                }
                return why.isEmpty() ? ReplayOutcome::ok() : ReplayOutcome::fail(why);
            }
        };

        // Dragged: some applications only follow sliderMoved() or wait for sliderReleased().
        class SliderReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                auto *slider = qobject_cast<QAbstractSlider *>(widget);
                if (action != actions::SetValue)
                    return ReplayOutcome::unsupported();
                QVariant wanted = args.value("value");
                // How far it goes depends on the size of the window and on what is in it: no more than that is meant.
                if (bool is_number = false; qobject_cast<QScrollBar *>(slider))
                    if (const double number = wanted.toDouble(&is_number); is_number && !std::isnan(number))
                        wanted = qBound(double(slider->minimum()), number, double(slider->maximum()));
                if (const auto why = whyNot(wanted, slider->minimum(), slider->maximum()); !why.isEmpty())
                    return ReplayOutcome::fail(why);
                const int value = wanted.toInt();
                QPointer<QAbstractSlider> guard(slider);
                input::focus(slider);
                if (guard && slider->value() != value)
                {
                    slider->setSliderDown(true);
                    if (guard)
                        slider->setSliderPosition(value);
                    if (guard)
                        slider->setSliderDown(false);
                }
                return ReplayOutcome::ok();
            }
        };
    } // namespace

    void registerValueReplays(ReplayRegistry &registry)
    {
        registry.add("QAbstractSpinBox", std::make_unique<SpinBoxReplay>());
        registry.add("QAbstractSlider", std::make_unique<SliderReplay>());
    }

} // namespace specter
