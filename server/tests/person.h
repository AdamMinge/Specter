#ifndef SPECTER_TEST_PERSON_H
#define SPECTER_TEST_PERSON_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QtTest>
#include <QtWidgets>
/* -------------------------------------------------------------------------- */

// What a person does, as the window system reports it: at the window, with a mouse that is always somewhere. QtTest's
// functions for widgets leave the window out, and with it the focus, popups, context menus and double clicks.
namespace person
{

    inline QWindow *windowOf(QWidget *widget) { return widget->window()->windowHandle(); }

    inline QPoint inWindow(QWidget *widget, const QPoint &pos) { return widget->mapTo(widget->window(), pos); }

    inline QPoint middle(QWidget *widget) { return widget->rect().center(); }

    inline void move(QWidget *widget, const QPoint &pos)
    {
        QTest::mouseMove(windowOf(widget), inWindow(widget, pos));
    }

    inline void press(QWidget *widget, const QPoint &pos, Qt::MouseButton button = Qt::LeftButton,
                      Qt::KeyboardModifiers modifiers = {})
    {
        QTest::mousePress(windowOf(widget), button, modifiers, inWindow(widget, pos));
    }

    inline void release(QWidget *widget, const QPoint &pos, Qt::MouseButton button = Qt::LeftButton,
                        Qt::KeyboardModifiers modifiers = {})
    {
        QTest::mouseRelease(windowOf(widget), button, modifiers, inWindow(widget, pos));
    }

    inline void click(QWidget *widget, const QPoint &pos, Qt::MouseButton button = Qt::LeftButton,
                      Qt::KeyboardModifiers modifiers = {})
    {
        QPointer<QWidget> guard(widget);
        const QPoint at = inWindow(widget, pos);
        QPointer<QWindow> window = windowOf(widget);
        QTest::mousePress(window, button, modifiers, at);
        if (window)
            QTest::mouseRelease(window, button, modifiers, at);
    }

    inline void click(QWidget *widget) { click(widget, middle(widget)); }

    inline void doubleClick(QWidget *widget, const QPoint &pos)
    {
        QTest::mouseDClick(windowOf(widget), Qt::LeftButton, {}, inWindow(widget, pos));
    }

    // What comes along with a letter: QtTest leaves it the letter also with Ctrl.
    inline QString textOf(QChar letter, Qt::KeyboardModifiers modifiers)
    {
        return modifiers & Qt::ControlModifier ? QString(QChar(letter.toUpper().unicode() & 0x1f)) : QString(letter);
    }

    inline void key(QWidget *widget, Qt::Key key, Qt::KeyboardModifiers modifiers = {})
    {
        QWidget *popup = QApplication::activePopupWidget();
        QWindow *window = windowOf(popup ? popup : widget);
        if (modifiers == Qt::ControlModifier && key >= Qt::Key_A && key <= Qt::Key_Z)
            QTest::sendKeyEvent(QTest::Click, window, key, textOf(QChar(int(key)), modifiers), modifiers);
        else
            QTest::keyClick(window, key, modifiers);
    }

    // Keys that are there before the application had time for anything else: no turn of the event loop between them.
    inline void hurry(QWidget *widget, const QString &text, Qt::KeyboardModifiers modifiers = {})
    {
        for (const QChar c : text)
            for (const auto type : {QEvent::KeyPress, QEvent::KeyRelease})
                qt_handleKeyEvent(windowOf(widget), type, c.toUpper().unicode(), modifiers, textOf(c, modifiers));
    }

    // Held down, the key comes again and again, as X11 and Windows tell it: `times` presses in all.
    inline void hold(QWidget *widget, Qt::Key key, const QString &text, int times)
    {
        QWindow *window = windowOf(widget);
        for (int i = 0; i < times; ++i)
        {
            if (i > 0)
                qt_handleKeyEvent(window, QEvent::KeyRelease, key, {}, text, true);
            qt_handleKeyEvent(window, QEvent::KeyPress, key, {}, text, i > 0);
        }
        qt_handleKeyEvent(window, QEvent::KeyRelease, key, {}, text, false);
    }

    // From here by that much, with the button down. At the window, as the widget may come along.
    inline void drag(QWidget *widget, const QPoint &from, const QPoint &by)
    {
        QWidget *window = widget->window();
        const QPoint start = inWindow(widget, from);
        move(window, start);
        press(window, start);
        for (int i = 1; i <= 10; ++i)
            move(window, start + by * i / 10);
        release(window, start + by);
    }

    inline void type(QWidget *widget, const QString &text)
    {
        for (const QChar c : text)
        {
            QWidget *popup = QApplication::activePopupWidget();
            QTest::keyClick(windowOf(popup ? popup : widget), c.toLatin1());
        }
    }

    inline void wheel(QWidget *widget, const QPoint &pos, int delta)
    {
        QTest::wheelEvent(windowOf(widget), inWindow(widget, pos), QPoint(0, delta));
    }

    inline QPoint cell(const QAbstractItemView *view, const QModelIndex &index)
    {
        return view->visualRect(index).center();
    }

    // The mouse goes over the menu to the entry: Qt takes a click without any way there for the one that opened it.
    inline void choose(QMenu *menu, QAction *action)
    {
        const QPoint at = menu->actionGeometry(action).center();
        for (int i = 8; i > 0; --i)
            move(menu, at - QPoint(i, 0));
        click(menu, at);
    }

} // namespace person

#endif // SPECTER_TEST_PERSON_H
