/* ----------------------------------- Local -------------------------------- */
#include "specter/server/call.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        // How long it takes says nothing about how much of `given` is right.
        bool isSameToken(const std::string &token, grpc::string_ref given)
        {
            volatile unsigned char difference = token.size() == given.size() ? 0 : 1;
            for (size_t i = 0; i < given.size(); ++i)
                difference = difference | (token[i % token.size()] ^ given.data()[i]);
            return difference == 0;
        }
    } // namespace

    /* ------------------------------------ Call -------------------------------- */

    Call::Call(CallLoop &loop, std::string name) : m_loop(loop), m_name(std::move(name))
    {
        m_loop.add(this);
    }

    Call::~Call() { m_loop.remove(this); }

    grpc::Status Call::permission() const
    {
        const auto &token = m_loop.token();
        if (token.empty())
            return grpc::Status::OK;
        const auto [first, last] = m_context.client_metadata().equal_range("specter-token");
        for (auto given = first; given != last; ++given)
        {
            if (isSameToken(token, given->second))
                return grpc::Status::OK;
        }
        return grpc::Status(
            grpc::StatusCode::UNAUTHENTICATED,
            first == last ? "This application was started with a token (SPECTER_SERVER_TOKEN) and answers only clients that "
                            "send the same one. This client sent none."
                          : "The token of this client is not the one that the application was started with "
                            "(SPECTER_SERVER_TOKEN).");
    }

    void Call::onDone(bool ok)
    {
        Q_UNUSED(ok);
        m_over = true;
        clientGone();
        deleteWhenOver();
    }

    void Call::deleteWhenOver()
    {
        if (m_over && !isBusy())
            delete this;
    }

    quint64 nextStreamId()
    {
        static std::atomic<quint64> last{0};
        return ++last;
    }

    /* ----------------------------------- Calls -------------------------------- */

    Calls::Calls(CallLoop &loop, std::shared_ptr<GuiSide> gui)
        : m_loop(loop), m_gui(std::move(gui)) {}

} // namespace specter
