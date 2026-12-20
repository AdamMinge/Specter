/* ----------------------------------- Local -------------------------------- */
#include "specter/record/translator.h"

#include "specter/record/item_path.h"
#include "specter/record/raw.h"
#include "specter/search/items.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAction>
#include <QActionGroup>
#include <QKeyEvent>
#include <QKeySequence>
/* --------------------------------- Standard ------------------------------- */
#include <algorithm>
/* -------------------------------------------------------------------------- */

namespace specter
{

    bool isNavigationKey(int key)
    {
        switch (key)
        {
        case Qt::Key_Left:
        case Qt::Key_Right:
        case Qt::Key_Up:
        case Qt::Key_Down:
        case Qt::Key_Home:
        case Qt::Key_End:
        case Qt::Key_PageUp:
        case Qt::Key_PageDown:
            return true;
        default:
            return false;
        }
    }

    bool isTypingKey(const Gesture &g)
    {
        if (g.kind == Gesture::Kind::InputMethod)
            return true;
        if (g.kind != Gesture::Kind::Key)
            return false;
        if (isNavigationKey(g.key))
            return true;

        // Standard editing shortcuts a text field handles itself. Not Find, Save, ...:
        // those are application shortcuts.
        static constexpr QKeySequence::StandardKey editing[] = {
            QKeySequence::SelectAll,          QKeySequence::Deselect,
            QKeySequence::Copy,               QKeySequence::Cut,
            QKeySequence::Paste,              QKeySequence::Undo,
            QKeySequence::Redo,               QKeySequence::Delete,
            QKeySequence::Backspace,          QKeySequence::DeleteStartOfWord,
            QKeySequence::DeleteEndOfWord,    QKeySequence::DeleteEndOfLine,
            QKeySequence::DeleteCompleteLine, QKeySequence::InsertLineSeparator,
        };
        const QKeyEvent event(QEvent::KeyPress, g.key, g.modifiers, g.text);
        if (std::any_of(std::begin(editing), std::end(editing),
                        [&event](auto key) { return event.matches(key); }))
            return true;

        return isPrintableKey(g);
    }

    bool isPrintableKey(const Gesture &g)
    {
        if (g.kind != Gesture::Kind::Key)
            return false;
        const bool shortcut = (g.modifiers & Qt::ControlModifier) && !(g.modifiers & Qt::AltModifier);
        return !shortcut && !g.text.isEmpty()
               && std::all_of(g.text.cbegin(), g.text.cend(), [](QChar c) { return c.isPrint(); });
    }

    bool isReturnKey(const Gesture &g)
    {
        return g.kind == Gesture::Kind::Key && (g.key == Qt::Key_Return || g.key == Qt::Key_Enter);
    }

    Action keyAction(const Gesture &g)
    {
        const QKeyEvent event(QEvent::KeyPress, g.key, g.modifiers, g.text);
        return makeAction(actions::KeyClick, RawFallback::keyArgs(&event));
    }

    QString entryText(QObject *object, int index) { return items::uniquePath(object, index).value_or(QString()); }

    Action chooseAction(int index, const QString &text, QObject *target)
    {
        return text.isEmpty() ? makeAction(actions::SetCurrentIndex, {{"index", index}}, target)
                              : makeAction(actions::SelectItem, {{"item", text}}, target);
    }

    Action triggerAction(QAction *action)
    {
        QVariantMap args;
        const auto *group = action->actionGroup();
        const bool stays =
            action->isChecked() && group && group->exclusionPolicy() == QActionGroup::ExclusionPolicy::Exclusive;
        if (action->isCheckable() && !stays)
            args["checked"] = !action->isChecked();
        return makeAction(actions::Trigger, std::move(args), action);
    }

    QVariantMap textArgs(const QString &text, bool secret)
    {
        if (secret)
            return {{"text", QString()}, {"masked", true}};
        return {{"text", text}};
    }

    QVariantMap itemArgs(const QAbstractItemView *view, const QModelIndex &index)
    {
        QVariantMap args{{"row", index.row()}, {"column", index.column()}, {"parent", itemPath(index)}};
        auto *object = const_cast<QAbstractItemView *>(view);
        if (const auto path = items::uniquePath(object, index))
        {
            args["item"] = *path;
            args["column"] = items::columnName(object, index.column());
        }
        return args;
    }

    bool isEditing(const QAbstractItemView *view)
    {
        // Reached through a member pointer: well defined, unlike a cast to a derived type.
        struct Access : QAbstractItemView
        {
            static bool editing(const QAbstractItemView *v) { return (v->*(&Access::state))() == EditingState; }
        };
        return Access::editing(view);
    }

    bool isCellEditor(const QAbstractItemView *view, const QWidget *cell)
    {
        // Qt does not tell the two kinds apart. But only for an editor that closes again the view is being edited, and
        // it is the one of the current item.
        if (!isEditing(view))
            return false;
        const auto *editor = view->indexWidget(view->currentIndex());
        return editor ? editor == cell : view->indexWidget(view->indexAt(cell->geometry().center())) == cell;
    }

    Outcome ActionTranslator::begin(Gesture &, QEvent *) { return Outcome::proceed(); }

    Outcome ActionTranslator::end(Gesture &, QEvent *) { return Outcome::unhandled(); }

    std::optional<QList<Action>> ActionTranslator::resolve(Gesture &) { return std::nullopt; }

    std::function<QList<Action>()> ActionTranslator::settle(QWidget *) { return nullptr; }

    void ActionTranslator::reset() {}

    TranslatorRegistry::TranslatorRegistry() = default;

    TranslatorRegistry::~TranslatorRegistry() = default;

    void TranslatorRegistry::add(
        const QByteArray &className, std::unique_ptr<ActionTranslator> translator)
    {
        m_all.push_back(translator.get());
        m_translators[className] = std::move(translator);
    }

    ActionTranslator *TranslatorRegistry::translatorFor(const QObject *widget) const
    {
        for (auto *mo = widget->metaObject(); mo; mo = mo->superClass())
            if (auto it = m_translators.find(mo->className()); it != m_translators.end())
                return it->second.get();
        return nullptr;
    }

    std::unique_ptr<TranslatorRegistry> TranslatorRegistry::createDefault()
    {
        auto registry = std::make_unique<TranslatorRegistry>();
        registerButtonTranslators(*registry);
        registerCalendarTranslators(*registry);
        registerRangeTranslators(*registry);
        registerTextTranslators(*registry);
        registerContainerTranslators(*registry);
        registerMenuTranslators(*registry);
        registerItemViewTranslators(*registry);
        registerGraphicsViewTranslators(*registry);
        return registry;
    }

} // namespace specter
