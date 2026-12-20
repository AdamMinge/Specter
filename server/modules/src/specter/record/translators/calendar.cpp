/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QCalendarWidget>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // The number in the cell that was pressed; 0 when it is no day, or none that can be chosen.
        int dayUnder(const Gesture &g)
        {
            constexpr int kWeekdays = 7;
            const auto *days = g.receiver ? qobject_cast<const QAbstractItemView *>(g.receiver->parentWidget()) : nullptr;
            if (!days || g.kind != Gesture::Kind::Mouse || g.button != Qt::LeftButton)
                return 0;
            const QModelIndex cell = days->indexAt(g.receiverPos);
            // Before the days there may be the number of the week.
            const bool is_day = cell.column() >= days->model()->columnCount() - kWeekdays && cell.flags() & Qt::ItemIsEnabled;
            return is_day ? cell.data().toInt() : 0;
        }

        // selectItem / doubleClickItem with the date. The cells have the number of the day only, and the next month has the
        // same ones.
        class CalendarTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                if (const auto *calendar = qobject_cast<QCalendarWidget *>(g.owner))
                {
                    g.pre["date"] = calendar->selectedDate();
                    if (calendar->selectionMode() == QCalendarWidget::SingleSelection)
                        g.pre["day"] = dayUnder(g);
                }
                return Outcome::proceed();
            }

            Outcome end(Gesture &, QEvent *) override { return Outcome::deferred(); }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                const auto *calendar = qobject_cast<QCalendarWidget *>(g.owner);
                if (!calendar)
                    return std::nullopt;
                // Also a click on the day that is selected already tells the application something.
                const QDate date = calendar->selectedDate();
                const bool clicked = g.pre.value("day").toInt() == date.day();
                if (!clicked && date == g.pre.value("date").toDate())
                    return std::nullopt;
                return QList<Action>{makeAction(clicked && g.doubleClick ? actions::DoubleClickItem : actions::SelectItem,
                                                {{"item", date.toString(Qt::ISODate)}})};
            }
        };
    } // namespace

    void registerCalendarTranslators(TranslatorRegistry &registry)
    {
        registry.add("QCalendarWidget", std::make_unique<CalendarTranslator>());
    }

} // namespace specter
