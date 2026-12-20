#ifndef SPECTER_OBSERVE_PREVIEW_OBSERVER_H
#define SPECTER_OBSERVE_PREVIEW_OBSERVER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QElapsedTimer>
#include <QImage>
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QWidget>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    // What `widget` looks like now, or `part` of it; no picture when there is nothing to see. GUI thread.
    LIB_SPECTER_API QImage pictureOf(QWidget *widget, const QRect *part = nullptr);
    // Any thread: packing takes longer than taking the picture.
    LIB_SPECTER_API QByteArray packAsPng(const QImage &image);

    /* ------------------------------- PreviewObserver -------------------------- */

    // Gives a picture of an object at the start, and another one when it looks different: a picture is taken only after
    // something in the object was painted, shown or hidden. An object that is gone, hidden or no widget gives an empty one.
    class LIB_SPECTER_API PreviewObserver : public QObject
    {
        Q_OBJECT

    public:
        explicit PreviewObserver(QObject *object);
        ~PreviewObserver() override;

        void start();
        void stop();
        [[nodiscard]] bool isObserving() const { return m_observing; }

        // After a picture it takes no other one until somebody calls this: so it never makes more than can be sent.
        void next();

        bool eventFilter(QObject *object, QEvent *event) override;

    Q_SIGNALS:
        void previewReported(const QImage &image);

    private:
        void lookSoon();
        void look();

    private:
        QPointer<QWidget> m_widget;
        bool m_observing = false;
        bool m_looking = false;
        bool m_changed = false; // since the last look
        bool m_taken = true;    // the last picture has been
        bool m_has_reported = false;
        QImage m_last;
        QTimer m_timer;
        QElapsedTimer m_since_last;
        qint64 m_pause_ms = 0;
    };

} // namespace specter

#endif // SPECTER_OBSERVE_PREVIEW_OBSERVER_H
