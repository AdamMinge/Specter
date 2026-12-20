/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractSlider>
#include <QAbstractSpinBox>
#include <QApplication>
#include <QDateTimeEdit>
#include <QDoubleSpinBox>
#include <QSpinBox>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Spin boxes, sliders, scroll bars, date/time edits: the value read before and
        // after a gesture (arrow click, wheel, keys, typing, drag) is the action.
        class RangeTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                g.pre["value"] = read(g.owner);
                // It ends the editing, and goes on to the dialog's default button.
                if (isReturnKey(g) && qobject_cast<QAbstractSpinBox *>(g.owner))
                    return Outcome::ready({makeAction(actions::PressReturn)});
                return Outcome::proceed();
            }

            Outcome end(Gesture &, QEvent *) override { return Outcome::deferred(); }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                if (!g.owner)
                    return std::nullopt;
                const QVariant now = read(g.owner);
                if (now != g.pre.value("value"))
                    return QList<Action>{action(now)};
                // Opening the calendar, or leafing through it, is nothing yet.
                const auto *popup = QApplication::activePopupWidget();
                if (isTypingKey(g) || g.inPopup || (popup && popup->parentWidget() == g.owner))
                    return QList<Action>{};
                return std::nullopt;
            }

        protected:
            [[nodiscard]] virtual QVariant read(QWidget *w) const = 0;
            [[nodiscard]] virtual Action action(const QVariant &value) const
            {
                return makeAction(actions::SetValue, {{"value", value}}, nullptr, true);
            }

            // Without keyboard tracking a spin box takes over what was typed when the focus leaves it: too late to
            // say that typing it was the action. So its text is read.
            static bool isPending(const QAbstractSpinBox *box)
            {
                return !box->keyboardTracking() && box->hasAcceptableInput();
            }
        };

        class SpinTranslator : public RangeTranslator
        {
            QVariant read(QWidget *w) const override
            {
                struct Access : QSpinBox
                {
                    static auto function() { return &Access::valueFromText; }
                };
                const auto *s = qobject_cast<QSpinBox *>(w);
                if (!s)
                    return {};
                return isPending(s) ? (s->*Access::function())(s->text()) : s->value();
            }
        };

        class DoubleSpinTranslator : public RangeTranslator
        {
            QVariant read(QWidget *w) const override
            {
                struct Access : QDoubleSpinBox
                {
                    static auto function() { return &Access::valueFromText; }
                };
                const auto *s = qobject_cast<QDoubleSpinBox *>(w);
                if (!s)
                    return {};
                return isPending(s) ? (s->*Access::function())(s->text()) : s->value();
            }
        };

        class SliderTranslator : public RangeTranslator
        {
            QVariant read(QWidget *w) const override
            {
                auto *s = qobject_cast<QAbstractSlider *>(w);
                return s ? QVariant(s->value()) : QVariant();
            }
        };

        class DateTimeTranslator : public RangeTranslator
        {
            QVariant read(QWidget *w) const override
            {
                struct Access : QDateTimeEdit
                {
                    static auto function() { return &Access::dateTimeFromText; }
                };
                const auto *d = qobject_cast<QDateTimeEdit *>(w);
                if (!d)
                    return {};
                const auto value = isPending(d) ? (d->*Access::function())(d->text()) : d->dateTime();
                // Milliseconds only where there are some: most recordings do without.
                return value.toString(value.time().msec() != 0 ? Qt::ISODateWithMs : Qt::ISODate);
            }

            Action action(const QVariant &value) const override
            {
                return makeAction(actions::SetDateTime, {{"value", value}}, nullptr, true);
            }
        };
    } // namespace

    void registerRangeTranslators(TranslatorRegistry &registry)
    {
        registry.add("QSpinBox", std::make_unique<SpinTranslator>());
        registry.add("QDoubleSpinBox", std::make_unique<DoubleSpinTranslator>());
        registry.add("QAbstractSlider", std::make_unique<SliderTranslator>());
        registry.add("QDateTimeEdit", std::make_unique<DateTimeTranslator>());
    }

} // namespace specter
