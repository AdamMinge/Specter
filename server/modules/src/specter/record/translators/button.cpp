/* ----------------------------------- Local -------------------------------- */
#include "specter/record/replay_tools.h"
#include "specter/record/translator.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAbstractButton>
#include <QAction>
#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QGroupBox>
#include <QKeyEvent>
#include <QMenu>
#include <QMouseEvent>
#include <QPushButton>
#include <QStyle>
#include <QStyleOptionToolButton>
#include <QToolButton>
/* --------------------------------- Standard ------------------------------- */
#include <memory>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // Left button released over the widget it was pressed on.
        bool releasedInside(const Gesture &g, QEvent *closing)
        {
            if (!closing || !g.owner || closing->type() != QEvent::MouseButtonRelease)
                return false;
            auto *e = static_cast<QMouseEvent *>(closing);
            return e->button() == Qt::LeftButton
                   && g.owner->rect().contains(
                       g.owner->mapFromGlobal(e->globalPosition().toPoint()));
        }

        // How often a button was clicked since the mouse was pressed on it: one that repeats does it while it is held.
        struct Clicks
        {
            int count = 0;
            QMetaObject::Connection connection;

            Clicks() = default;
            Clicks(const Clicks &) = delete;
            Clicks &operator=(const Clicks &) = delete;
            ~Clicks() { QObject::disconnect(connection); }

            static std::shared_ptr<Clicks> of(QAbstractButton *button)
            {
                auto clicks = std::make_shared<Clicks>();
                clicks->connection = QObject::connect(button, &QAbstractButton::clicked, button,
                                                      [seen = std::weak_ptr(clicks)] {
                                                          if (const auto held = seen.lock())
                                                              ++held->count;
                                                      });
                return clicks;
            }
        };

        // click / setChecked of QAbstractButton and QToolButton. Whether the gesture
        // really clicks the button is read from its pressed (isDown) state just before
        // the release, which is the state Qt itself checks.
        class ButtonTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                auto *b = qobject_cast<QAbstractButton *>(g.owner);
                if (!b)
                    return Outcome::proceed();
                g.pre["checked"] = b->isChecked();
                if (b->autoRepeat() && !b->isCheckable())
                    g.pre["clicks"] = QVariant::fromValue(Clicks::of(b));
                // Pressing it opens a menu: the item chosen there is the action.
                if (g.kind == Gesture::Kind::Mouse && g.button == Qt::LeftButton && opensMenu(b, g.pos))
                    return Outcome::ready();
                if (!isReturnKey(g))
                    return Outcome::proceed();
                // Return/Enter clicks a default or auto-default push button on key press.
                if (auto *p = qobject_cast<QPushButton *>(b);
                    p && p->isEnabled() && (p->autoDefault() || p->isDefault()))
                    return clicked(g, b);
                return Outcome::proceed();
            }

            Outcome end(Gesture &g, QEvent *closing) override
            {
                auto *b = qobject_cast<QAbstractButton *>(g.owner);
                const bool down = b && closing && b->isEnabled() && b->isDown();
                if (down
                    && ((g.kind == Gesture::Kind::Mouse && releasedInside(g, closing))
                        || (g.kind == Gesture::Kind::Key && g.key == Qt::Key_Space
                            && closing->type() == QEvent::KeyRelease)))
                    return clicked(g, b);
                // Held until its menu came up.
                if (const auto *tool = qobject_cast<QToolButton *>(b);
                    !closing && tool && tool->menu() && tool->menu()->isVisible())
                    return Outcome::ready();
                // Drawn away from it, or disabled, after some.
                if (const int before = clicksOf(g); b && before > 0)
                    return Outcome::ready({makeAction(actions::Click, clickArgs(g, before))});
                return Outcome::unhandled();
            }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                auto *b = qobject_cast<QAbstractButton *>(g.owner);
                if (!b || b->isChecked() == g.pre.value("checked").toBool())
                    return std::nullopt;
                return QList<Action>{
                    makeAction(actions::SetChecked, {{"checked", b->isChecked()}})};
            }

        protected:
            static int clicksOf(const Gesture &g)
            {
                const auto clicks = g.pre.value("clicks").value<std::shared_ptr<Clicks>>();
                return clicks ? clicks->count : 0;
            }

            static QVariantMap clickArgs(const Gesture &g, int times)
            {
                QVariantMap args;
                if (times > 1)
                    args["times"] = qMin(times, replay::kMostTimes);
                if (const auto held = replay::modifiersName(g.modifiers); g.kind == Gesture::Kind::Mouse && !held.isEmpty())
                    args["modifiers"] = held;
                return args;
            }

            // Whether a press at `pos` does.
            [[nodiscard]] virtual bool opensMenu(const QAbstractButton *b, const QPoint & /*pos*/) const
            {
                auto *p = qobject_cast<const QPushButton *>(b);
                return p && p->menu();
            }

            virtual Outcome clicked(Gesture &g, QAbstractButton *b)
            {
                // Where "checked" does not tell which of three states it is, the click does.
                if (const auto *box = qobject_cast<QCheckBox *>(b); box && box->isTristate())
                    return Outcome::ready({makeAction(actions::Click)});
                if (b->isCheckable())
                    return Outcome::deferred(); // the new state is only known afterwards
                return Outcome::ready({makeAction(actions::Click, clickArgs(g, clicksOf(g) + 1))});
            }
        };

        // A tool button with a default action triggers it; one that only opens a menu
        // records nothing (the item chosen in the menu is recorded).
        class ToolButtonTranslator : public ButtonTranslator
        {
        protected:
            bool opensMenu(const QAbstractButton *b, const QPoint &pos) const override
            {
                auto *tb = qobject_cast<const QToolButton *>(b);
                if (!tb || !tb->menu())
                    return false;
                return tb->popupMode() == QToolButton::InstantPopup
                       || (tb->popupMode() == QToolButton::MenuButtonPopup && arrowOf(tb).contains(pos));
            }

            static QRect arrowOf(const QToolButton *button)
            {
                struct Access : QToolButton
                {
                    static auto function() { return &Access::initStyleOption; }
                };
                QStyleOptionToolButton option;
                (button->*Access::function())(&option);
                return button->style()->subControlRect(QStyle::CC_ToolButton, &option, QStyle::SC_ToolButtonMenu, button);
            }

            Outcome clicked(Gesture &g, QAbstractButton *b) override
            {
                auto *tb = qobject_cast<QToolButton *>(b);
                if (!tb)
                    return ButtonTranslator::clicked(g, b);
                if (tb->menu() && tb->popupMode() == QToolButton::InstantPopup)
                    return Outcome::ready();
                if (auto *a = tb->defaultAction())
                {
                    if (a->menu())
                        return Outcome::ready();
                    return Outcome::ready({triggerAction(a)});
                }
                return ButtonTranslator::clicked(g, b);
            }
        };

        // A group box with a check box in its title.
        class GroupBoxTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                if (auto *box = qobject_cast<QGroupBox *>(g.owner))
                    g.pre["checked"] = box->isChecked();
                return Outcome::proceed();
            }

            Outcome end(Gesture &, QEvent *) override { return Outcome::deferred(); }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                auto *box = qobject_cast<QGroupBox *>(g.owner);
                if (!box || !box->isCheckable() || box->isChecked() == g.pre.value("checked").toBool())
                    return std::nullopt;
                return QList<Action>{makeAction(actions::SetChecked, {{"checked", box->isChecked()}})};
            }
        };

        // An entry chosen from the list (also the one it has already), or with keys and wheel: selectItem. What is typed in
        // an editable one is setText and pressReturn. Opening the list, and leaving it, is nothing.
        class ComboTranslator : public ActionTranslator
        {
        public:
            Outcome begin(Gesture &g, QEvent *) override
            {
                auto *box = qobject_cast<QComboBox *>(g.owner);
                if (!box)
                    return Outcome::proceed();
                g.pre["index"] = box->currentIndex();
                g.pre["text"] = textOf(box);
                const bool open = isOpen(box);
                g.pre["open"] = open;
                if (open)
                    noteCheckBox(g, box->view());
                if (isReturnKey(g))
                {
                    if (open)
                        noteChosen(g, box, box->view()->currentIndex());
                    else if (box->isEditable())
                        return Outcome::ready({makeAction(actions::PressReturn)});
                }
                return Outcome::proceed();
            }

            Outcome end(Gesture &g, QEvent *closing) override
            {
                auto *box = qobject_cast<QComboBox *>(g.owner);
                if (box && closing && closing->type() == QEvent::MouseButtonRelease && isOpen(box))
                {
                    const auto *list = box->view();
                    const auto *e = static_cast<QMouseEvent *>(closing);
                    const QPoint at = list->viewport()->mapFromGlobal(e->globalPosition().toPoint());
                    if (e->button() == Qt::LeftButton && list->viewport()->rect().contains(at))
                        noteChosen(g, box, list->indexAt(at));
                }
                return Outcome::deferred();
            }

            std::optional<QList<Action>> resolve(Gesture &g) override
            {
                auto *box = qobject_cast<QComboBox *>(g.owner);
                if (!box)
                    return std::nullopt;
                const bool open = isOpen(box);
                // "Choose several" keeps its list open, and has no current entry.
                if (const auto pointed = g.pre.value("pointed").value<QPersistentModelIndex>();
                    pointed.isValid() && pointed.data(Qt::CheckStateRole) != g.pre.value("check"))
                    return QList<Action>{checked(box, pointed)};
                if (const int chosen = g.pre.value("chosen", -1).toInt(); chosen >= 0 && !open)
                    return QList<Action>{chooseAction(chosen, g.pre.value("entry").toString())};
                if (const int now = box->currentIndex(); now != g.pre.value("index").toInt())
                    return QList<Action>{chooseAction(now, entryText(box, now))};
                if (const QString text = textOf(box); text != g.pre.value("text").toString())
                    return QList<Action>{makeAction(actions::SetText, textArgs(text, g.secret), nullptr, true)};
                if (g.kind == Gesture::Kind::Mouse || open || g.pre.value("open").toBool()
                    || (box->isEditable() && isTypingKey(g)))
                    return QList<Action>{};
                return std::nullopt;
            }

        private:
            // A combo box makes its list when it is first asked for it: the popup is looked up instead.
            static bool isOpen(const QComboBox *box)
            {
                const auto *popup = QApplication::activePopupWidget();
                return popup && popup->parentWidget() == box && box->view()->window() == popup;
            }

            static QString textOf(const QComboBox *box)
            {
                return box->isEditable() ? box->currentText() : QString();
            }

            // The entry of the open list that the gesture is about, and whether it is checked before that.
            static void noteCheckBox(Gesture &g, const QAbstractItemView *list)
            {
                const QModelIndex pointed = g.kind != Gesture::Kind::Mouse     ? list->currentIndex()
                                            : g.receiver == list->viewport() ? list->indexAt(g.receiverPos)
                                                                             : QModelIndex();
                g.pre["pointed"] = QVariant::fromValue(QPersistentModelIndex(pointed));
                g.pre["check"] = pointed.data(Qt::CheckStateRole);
            }

            static Action checked(QComboBox *box, const QPersistentModelIndex &entry)
            {
                QVariantMap args{{"checked", entry.data(Qt::CheckStateRole).toInt() == Qt::Checked}};
                if (const QString text = entryText(box, entry.row()); !text.isEmpty())
                    args["item"] = text;
                else
                    args.insert({{"row", entry.row()}, {"column", 0}, {"parent", QString()}});
                return makeAction(actions::CheckItem, std::move(args));
            }

            // The entry as it is now, not what the application makes of it or of the whole list when it is chosen.
            static void noteChosen(Gesture &g, QComboBox *box, const QModelIndex &entry)
            {
                if (!entry.isValid() || !(entry.flags() & Qt::ItemIsEnabled))
                    return;
                g.pre["chosen"] = entry.row();
                g.pre["entry"] = entryText(box, entry.row());
            }
        };
    } // namespace

    void registerButtonTranslators(TranslatorRegistry &registry)
    {
        registry.add("QAbstractButton", std::make_unique<ButtonTranslator>());
        registry.add("QToolButton", std::make_unique<ToolButtonTranslator>());
        registry.add("QGroupBox", std::make_unique<GroupBoxTranslator>());
        registry.add("QComboBox", std::make_unique<ComboTranslator>());
    }

} // namespace specter
