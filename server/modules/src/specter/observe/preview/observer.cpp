/* ----------------------------------- Local -------------------------------- */
#include "specter/observe/preview/observer.h"

#include "specter/log/log.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QBuffer>
#include <QCoreApplication>
#include <QEvent>
#include <QPixmap>
#include <QWindow>
/* --------------------------------- Standard ------------------------------- */
#include <utility>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        constexpr qint64 kAtMostEveryMs = 100;
        constexpr qint64 kShareOfTime = 5; // a large window takes long: never more than a fifth of the time
    } // namespace

    QImage pictureOf(QWidget *widget, const QRect *part)
    {
        if (!widget || !widget->isVisible() || widget->size().isEmpty())
            return {};
        const auto rect = part ? part->intersected(widget->rect()) : widget->rect();
        return rect.isEmpty() ? QImage{} : widget->grab(rect).toImage();
    }

    QByteArray packAsPng(const QImage &image)
    {
        QByteArray data;
        if (image.isNull())
            return data;
        QBuffer buffer(&data);
        if (!buffer.open(QIODevice::WriteOnly) || !image.save(&buffer, "PNG"))
            return {};
        return data;
    }

    /* ------------------------------ PreviewObserver --------------------------- */

    PreviewObserver::PreviewObserver(QObject *object) : m_widget(qobject_cast<QWidget *>(object))
    {
        m_timer.setSingleShot(true);
        connect(&m_timer, &QTimer::timeout, this, &PreviewObserver::look);
        if (m_widget)
            connect(
                m_widget, &QObject::destroyed, this,
                [this]
                {
                    m_changed = true;
                    lookSoon();
                });
    }

    PreviewObserver::~PreviewObserver() { stop(); }

    void PreviewObserver::start()
    {
        if (m_observing)
            return;
        m_observing = true;
        qCDebug(log::lcObserve, "preview observer started");
        QCoreApplication::instance()->installEventFilter(this);
        m_changed = true;
        lookSoon();
    }

    void PreviewObserver::stop()
    {
        if (!std::exchange(m_observing, false))
            return;
        qCDebug(log::lcObserve, "preview observer stopped");
        if (auto *app = QCoreApplication::instance())
            app->removeEventFilter(this);
        m_timer.stop();
    }

    void PreviewObserver::next()
    {
        m_taken = true;
        lookSoon();
    }

    bool PreviewObserver::eventFilter(QObject *object, QEvent *event)
    {
        if (m_looking || m_changed || !m_widget || !object->isWidgetType())
            return false;
        const auto *widget = static_cast<QWidget *>(object);
        switch (event->type())
        {
        case QEvent::Paint:
        case QEvent::Resize:
        case QEvent::Show:
        case QEvent::Hide:
            m_changed = widget == m_widget || m_widget->isAncestorOf(widget);
            break;
        case QEvent::UpdateRequest:
        {
            // A window that is minimized or covered is not painted, but its picture can be taken all the same.
            const auto *window = widget->windowHandle();
            m_changed = widget == m_widget->window() && window && !window->isExposed();
            break;
        }
        default:
            break;
        }
        if (m_changed)
            lookSoon();
        return false;
    }

    void PreviewObserver::lookSoon()
    {
        if (!m_observing || !m_changed || !m_taken || m_timer.isActive())
            return;
        const auto passed = m_since_last.isValid() ? m_since_last.elapsed() : m_pause_ms;
        m_timer.start(int(qMax<qint64>(0, m_pause_ms - passed)));
    }

    void PreviewObserver::look()
    {
        QElapsedTimer timer;
        timer.start();
        m_changed = false;
        m_looking = true; // taking a picture paints as well
        auto image = pictureOf(m_widget);
        const auto is_same = m_has_reported && image == m_last;
        m_looking = false;
        m_pause_ms = qMax(kAtMostEveryMs, kShareOfTime * timer.elapsed());
        m_since_last.start();
        if (is_same)
            return;

        m_has_reported = true;
        m_last = image;
        m_taken = false;
        Q_EMIT previewReported(image);
    }

} // namespace specter
