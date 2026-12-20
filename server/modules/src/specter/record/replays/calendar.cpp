/* ----------------------------------- Local -------------------------------- */
#include "specter/record/replay_tools.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractItemView>
#include <QCalendarWidget>
#include <QPointer>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // The cell of a day in the month that is shown. Only the numbers are there, and the last days of the month before
        // come first.
        QModelIndex cellOf(const QAbstractItemView *days, int day)
        {
            constexpr int kWeeks = 6;
            constexpr int kWeekdays = 7;
            const auto *model = days->model();
            int at = 0;
            for (int row = model->rowCount() - kWeeks; row < model->rowCount(); ++row)
                for (int column = model->columnCount() - kWeekdays; column < model->columnCount(); ++column)
                {
                    const QModelIndex cell = model->index(row, column);
                    if (at > 0 || cell.data().toInt() == 1)
                        ++at;
                    if (at == day)
                        return cell;
                }
            return {};
        }

        class CalendarReplay : public ReplayHandler
        {
        public:
            ReplayOutcome replay(QWidget *widget, const QString &action, const QVariantMap &args) const override
            {
                if (action != actions::SelectItem && action != actions::DoubleClickItem)
                    return ReplayOutcome::unsupported();
                auto *calendar = qobject_cast<QCalendarWidget *>(widget);
                const QString text = args.value("item").toString();
                const QDate date = QDate::fromString(text, Qt::ISODate);
                if (const auto why = whyNot(calendar, date, text); !why.isEmpty())
                    return ReplayOutcome::fail(why);
                QPointer<QCalendarWidget> guard(calendar);
                if (calendar->yearShown() != date.year() || calendar->monthShown() != date.month())
                    calendar->setCurrentPage(date.year(), date.month());
                if (guard && !click(calendar, date.day(), action == actions::DoubleClickItem) && guard)
                    calendar->setSelectedDate(date);
                return ReplayOutcome::ok();
            }

        private:
            static QString whyNot(const QCalendarWidget *calendar, const QDate &date, const QString &text)
            {
                if (!date.isValid())
                    return QStringLiteral("'%1' is no day like 2024-02-29").arg(text);
                if (calendar->selectionMode() == QCalendarWidget::NoSelection)
                    return QStringLiteral("nothing can be selected in this calendar");
                if (date < calendar->minimumDate() || date > calendar->maximumDate())
                    return QStringLiteral("%1 is not within %2 and %3")
                        .arg(text, calendar->minimumDate().toString(Qt::ISODate), calendar->maximumDate().toString(Qt::ISODate));
                return {};
            }

            // False, with nothing done, when a person could not reach the day.
            static bool click(const QCalendarWidget *calendar, int day, bool twice)
            {
                auto *days = calendar->findChild<QAbstractItemView *>();
                const auto point = days ? replay::pointOf(days, cellOf(days, day)) : std::nullopt;
                if (!point)
                    return false;
                return twice ? replay::doubleClick(days->viewport(), *point) : replay::click(days->viewport(), *point);
            }
        };
    } // namespace

    void registerCalendarReplays(ReplayRegistry &registry)
    {
        registry.add("QCalendarWidget", std::make_unique<CalendarReplay>());
    }

} // namespace specter
