/* ----------------------------------- Local -------------------------------- */
#include "specter/service/object.h"

#include "specter/module.h"
#include "specter/observe/property/observer.h"
#include "specter/observe/tree/observer.h"
#include "specter/search/items.h"
#include "specter/search/utils.h"
#include "specter/server/call.h"
#include "specter/service/utils.h"
#include "specter/service/value.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QAction>
#include <QApplication>
#include <QJsonDocument>
#include <QJsonParseError>
#include <QMenu>
#include <QMenuBar>
#include <QMetaMethod>
#include <QMetaProperty>
#include <QToolBar>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <limits>
#include <optional>
#include <queue>
#include <set>
/* -------------------------------------------------------------------------- */

namespace specter
{

    namespace
    {
        using google::protobuf::Empty;
        namespace proto = specter_proto;

        /* ----------------------------------- The tree ----------------------------- */

        Answer<proto::ObjectTree> getTree(const proto::OptionalObjectId &request)
        {
            auto objects = QObjectList{};
            if (request.has_id())
            {
                const auto [status, object] = tryGetSingleObject(request.id());
                if (!status.ok())
                    return status;
                objects.append(object);
            }
            else
            {
                objects = getTopLevelObjects();
            }

            proto::ObjectTree tree;
            std::queue<std::pair<QObject *, proto::ObjectNode *>> to_do;
            for (auto *object : objects)
                to_do.emplace(object, tree.add_roots());
            while (!to_do.empty())
            {
                const auto [object, node] = to_do.front();
                to_do.pop();
                *node->mutable_object_id() = messageOf(object);
                for (auto *child : object->children())
                    to_do.emplace(child, node->add_children());
            }
            return tree;
        }

        Answer<proto::ObjectIds> find(const proto::ObjectSearchQuery &request)
        {
            // A query that cannot be read would find nothing, and nobody would know why.
            auto parser_error = QJsonParseError{};
            const auto document =
                QJsonDocument::fromJson(QByteArray::fromStdString(request.query()), &parser_error);
            if (!document.isObject())
                return badRequest(
                    "the query is not a JSON object: " +
                    (parser_error.error == QJsonParseError::NoError
                         ? QStringLiteral("it is another JSON value")
                         : parser_error.errorString()));

            proto::ObjectIds ids;
            const auto query = ObjectQuery::fromString(QString::fromStdString(request.query()));
            if (const auto problem = searcher().problemOf(query); !problem.isEmpty())
                return badRequest(problem);
            for (const auto *object : searcher().getObjects(query))
                *ids.add_ids() = messageOf(object);
            return ids;
        }

        Answer<proto::ObjectSearchQuery> getObjectQuery(const proto::ObjectId &request)
        {
            const auto [status, object] = tryGetSingleObject(request);
            if (!status.ok())
                return status;
            proto::ObjectSearchQuery query;
            query.set_query(searcher().getQuery(object).toString().toStdString());
            return query;
        }

        // "0" for a window, which has none.
        Answer<proto::ObjectId> getParent(const proto::ObjectId &request)
        {
            const auto [status, object] = tryGetSingleObject(request);
            if (!status.ok())
                return status;
            return messageOf(object->parent());
        }

        Answer<proto::ObjectIds> getChildren(const proto::ObjectId &request)
        {
            const auto [status, object] = tryGetSingleObject(request);
            if (!status.ok())
                return status;
            proto::ObjectIds ids;
            for (const auto *child : object->children())
                *ids.add_ids() = messageOf(child);
            return ids;
        }

        /* ---------------------------------- Methods ------------------------------- */

        bool canBeCalled(const QMetaMethod &method)
        {
            return method.access() == QMetaMethod::Public &&
                   (method.methodType() == QMetaMethod::Slot || method.methodType() == QMetaMethod::Method);
        }

        // How far an argument is from what a method takes: an int for a double is nearer than its text.
        int distance(const google::protobuf::Value &given, QMetaType wanted)
        {
            using Kind = google::protobuf::Value;
            const auto id = wanted.id();
            const bool is_float = id == QMetaType::Double || id == QMetaType::Float;
            const bool is_whole = id == QMetaType::Int || id == QMetaType::UInt || id == QMetaType::LongLong ||
                                  id == QMetaType::ULongLong || id == QMetaType::Long || id == QMetaType::ULong ||
                                  id == QMetaType::Short || id == QMetaType::UShort;
            switch (given.kind_case())
            {
            case Kind::kNumberValue:
            {
                const double number = given.number_value();
                const bool given_whole = number == double(qint64(number));
                if (is_whole)
                    return given_whole ? 0 : 5;
                if (is_float)
                    return given_whole ? 1 : 0;
                return wanted.flags().testFlag(QMetaType::IsEnumeration) ? 2 : id == QMetaType::Bool ? 4 : 3;
            }
            case Kind::kBoolValue:
                return id == QMetaType::Bool ? 0 : 3;
            case Kind::kStringValue:
                return id == QMetaType::QString ? 0 : wanted.flags().testFlag(QMetaType::IsEnumeration) ? 1 : 3;
            case Kind::kListValue:
                return id == QMetaType::QVariantList ? 1 : id == QMetaType::QStringList ? 0 : 3;
            default:
                return convertIntoVariant(given).metaType() == wanted ? 0 : 2;
            }
        }

        bool takesAnything(QMetaType type) { return type.id() == QMetaType::QVariant; }

        // "Method 'add' takes 1 or 2 arguments, not 3."
        QString wrongCount(const QByteArray &name, const std::set<int> &counts, int given)
        {
            QStringList words;
            for (const int count : counts)
                words << (count == 0 ? QStringLiteral("no") : QString::number(count));
            const auto last = words.takeLast();
            const auto all = words.isEmpty() ? last : words.join(QStringLiteral(", ")) + QStringLiteral(" or ") + last;
            return QStringLiteral("Method '%1' takes %2 %3, not %4.")
                .arg(QString::fromUtf8(name), all,
                     *counts.rbegin() == 1 ? QStringLiteral("argument") : QStringLiteral("arguments"))
                .arg(given);
        }

        struct Candidate
        {
            QMetaMethod method;
            QVariantList arguments;
        };

        // The method of this name that fits the arguments best; the first one among equals.
        std::optional<Candidate> chooseMethod(
            const QObject *object, const QByteArray &name,
            const google::protobuf::RepeatedPtrField<google::protobuf::Value> &arguments, QString &why_not)
        {
            std::optional<Candidate> best;
            std::set<int> counts; // of arguments, that methods of this name take
            bool has_this_count = false;
            int best_distance = std::numeric_limits<int>::max();
            const auto *type = object->metaObject();
            for (int i = 0; i < type->methodCount(); ++i)
            {
                const auto method = type->method(i);
                if (method.name() != name || !canBeCalled(method))
                    continue;
                counts.insert(method.parameterCount());
                if (method.parameterCount() != arguments.size())
                    continue;
                has_this_count = true;

                int total = 0;
                QVariantList converted;
                for (int j = 0; j < method.parameterCount(); ++j)
                {
                    const auto wanted = method.parameterMetaType(j);
                    // A QVariant takes everything, also nothing.
                    const auto argument =
                        wanted.isValid() ? convertIntoVariant(arguments.at(j), wanted) : QVariant();
                    if (!argument.isValid() && !takesAnything(wanted))
                    {
                        why_not = QStringLiteral("Failed to convert parameter %1 for method %2")
                                      .arg(j)
                                      .arg(QString::fromUtf8(name));
                        break;
                    }
                    total += distance(arguments.at(j), wanted);
                    converted.append(argument);
                }
                if (converted.size() == arguments.size() && total < best_distance)
                {
                    best_distance = total;
                    best = Candidate{method, converted};
                }
            }
            if (!counts.empty() && !has_this_count)
                why_not = wrongCount(name, counts, int(arguments.size()));
            return best;
        }

        Answer<proto::MethodResult> callMethod(const proto::MethodCall &request)
        {
            const auto [status, object] = tryGetSingleObject(request.object_id());
            if (!status.ok())
                return status;

            QString why_not = QStringLiteral("Method '%1' is unknown.")
                                  .arg(QString::fromStdString(request.method_name()));
            const auto chosen = chooseMethod(
                object, QByteArray::fromStdString(request.method_name()), request.arguments(), why_not);
            if (!chosen)
                return badRequest(why_not);

            // As moc's code wants it: the place for the result first, then the arguments. A result gets no place when Qt does
            // not know its type, or when there is none of this type without a value. The method is called all the same.
            const auto result_type = chosen->method.returnMetaType();
            auto arguments = chosen->arguments;
            QVariant result;
            std::vector<void *> places;
            if (takesAnything(result_type))
            {
                places.push_back(&result);
            }
            else
            {
                if (result_type.isValid() && result_type.id() != QMetaType::Void)
                    result = QVariant(result_type);
                places.push_back(result.isValid() ? result.data() : nullptr);
            }
            for (int i = 0; i < arguments.size(); ++i)
                places.push_back(
                    takesAnything(chosen->method.parameterMetaType(i)) ? &arguments[i] : arguments[i].data());
            QMetaObject::metacall(
                object, QMetaObject::InvokeMetaMethod, chosen->method.methodIndex(), places.data());

            proto::MethodResult answer;
            *answer.mutable_value() = convertIntoValue(result);
            answer.set_finished(true);
            return answer;
        }

        Answer<proto::Methods> getMethods(const proto::ObjectId &request)
        {
            const auto [status, object] = tryGetSingleObject(request);
            if (!status.ok())
                return status;

            proto::Methods methods;
            const auto *type = object->metaObject();
            for (int i = 0; i < type->methodCount(); ++i)
            {
                const auto method = type->method(i);
                if (!canBeCalled(method))
                    continue;

                proto::Method description;
                description.set_method_name(method.name().toStdString());
                const auto names = method.parameterNames();
                bool is_known = true;
                for (int j = 0; j < method.parameterCount() && is_known; ++j)
                {
                    const auto wanted = method.parameterMetaType(j);
                    is_known = wanted.isValid();
                    if (!is_known)
                        break;
                    auto *parameter = description.add_parameters();
                    parameter->set_parameter_name(
                        names.at(j).isEmpty() ? "arg" + std::to_string(j) : names.at(j).toStdString());
                    *parameter->mutable_default_value() = convertIntoValue(QVariant(wanted));
                }
                if (is_known)
                    *methods.add_methods() = std::move(description);
            }
            return methods;
        }

        /* --------------------------------- Properties ----------------------------- */

        Answer<proto::Properties> getProperties(const proto::ObjectId &request)
        {
            const auto [status, object] = tryGetSingleObject(request);
            if (!status.ok())
                return status;

            const auto *type = object->metaObject();
            proto::Properties properties;
            for (const auto &name : propertiesToLookAt(object))
            {
                auto *property = properties.add_properties();
                property->set_property_name(name.toStdString());
                *property->mutable_value() = convertIntoValue(object->property(name.constData()));
                property->set_read_only(!type->property(type->indexOfProperty(name.constData())).isWritable());
            }
            return properties;
        }

        Answer<proto::Property> getProperty(const proto::PropertyRequest &request)
        {
            const auto [status, object] = tryGetSingleObject(request.object_id());
            if (!status.ok())
                return status;

            const auto name = QByteArray::fromStdString(request.property_name());
            const auto index = object->metaObject()->indexOfProperty(name.constData());
            if (index < 0 && !object->dynamicPropertyNames().contains(name))
                return grpc::Status(
                    grpc::StatusCode::NOT_FOUND, "Property '" + request.property_name() + "' was not found.");

            proto::Property property;
            property.set_property_name(request.property_name());
            *property.mutable_value() = convertIntoValue(object->property(name.constData()));
            property.set_read_only(index >= 0 && !object->metaObject()->property(index).isWritable());
            return property;
        }

        // A property of the type QVariant takes anything. What it holds now stays of its type as long as the new value can be
        // one of those: the protocol does not tell a whole number from another one.
        QVariant newValue(const google::protobuf::Value &value, QMetaType type, const QVariant &current)
        {
            if (!takesAnything(type))
                return convertIntoVariant(value, type, current);
            const auto same = current.isValid() ? convertIntoVariant(value, current.metaType(), current) : QVariant();
            return same.isValid() ? same : convertIntoVariant(value);
        }

        Answer<Empty> updateProperty(const proto::PropertyUpdate &request)
        {
            const auto [status, object] = tryGetSingleObject(request.object_id());
            if (!status.ok())
                return status;

            const auto name = QByteArray::fromStdString(request.property_name());
            const auto shown = QString::fromUtf8(name);
            const auto current = object->property(name.constData());
            const auto index = object->metaObject()->indexOfProperty(name.constData());
            const auto type = index >= 0 ? object->metaObject()->property(index).metaType() : current.metaType();
            if (!type.isValid())
                return badRequest(QStringLiteral("Property '%1' type is unknown.").arg(shown));

            const auto value = newValue(request.value(), type, current);
            if (!value.isValid() && !takesAnything(type))
                return badRequest(QStringLiteral("Property '%1' value is incorrect.").arg(shown));

            if (index >= 0 && !object->metaObject()->property(index).isWritable())
                return badRequest(QStringLiteral("Property '%1' could not be set. "
                                                 "The property may not exist or is not writable.")
                                      .arg(shown));

            // It says false for a dynamic property, also when it has set it. The object may be gone by now.
            if (!object->setProperty(name.constData(), value) && index >= 0)
                return badRequest(QStringLiteral("Property '%1' set failed.").arg(shown));
            return Empty{};
        }

        /* ----------------------------------- Items -------------------------------- */

        grpc::Status statusOf(items::Problem problem, const QString &message)
        {
            switch (problem)
            {
            case items::Problem::None:
                return grpc::Status::OK;
            case items::Problem::NoSuchItem:
                return grpc::Status(grpc::StatusCode::NOT_FOUND, message.toStdString());
            case items::Problem::Ambiguous:
                return grpc::Status(grpc::StatusCode::FAILED_PRECONDITION, message.toStdString());
            default:
                return badRequest(message);
            }
        }

        void write(const QRect &rect, proto::Rect *out)
        {
            out->set_x(rect.x());
            out->set_y(rect.y());
            out->set_width(rect.width());
            out->set_height(rect.height());
        }

        proto::Item messageOf(const items::Item &item)
        {
            proto::Item out;
            out.set_row(item.row);
            out.set_column(item.column);
            out.set_parent(item.parent.toStdString());
            out.set_text(item.text.toStdString());
            out.set_path(item.path.toStdString());
            if (item.value.isValid())
                *out.mutable_value() = convertIntoValue(item.value);
            switch (item.check)
            {
            case items::Check::None:
                out.set_check(proto::Item::NONE);
                break;
            case items::Check::Unchecked:
                out.set_check(proto::Item::UNCHECKED);
                break;
            case items::Check::Partially:
                out.set_check(proto::Item::PARTIALLY);
                break;
            case items::Check::Checked:
                out.set_check(proto::Item::CHECKED);
                break;
            }
            out.set_selected(item.selected);
            out.set_current(item.current);
            out.set_enabled(item.enabled);
            out.set_expanded(item.expanded);
            out.set_children(item.children);
            if (item.bounds)
                write(*item.bounds, out.mutable_bounds());
            return out;
        }

        Answer<proto::ItemsPage> getItems(const proto::ItemsRequest &request)
        {
            const auto [status, object] = tryGetSingleObject(request.object_id());
            if (!status.ok())
                return status;
            const auto page = items::list(
                object, QString::fromStdString(request.parent()), request.first_row(), request.rows(),
                request.below());
            if (page.problem != items::Problem::None)
                return statusOf(page.problem, page.message);

            proto::ItemsPage out;
            out.set_row_count(page.rowCount);
            out.set_column_count(page.columnCount);
            out.set_more(page.more);
            for (const auto &column : page.columns)
                out.add_columns(column.toStdString());
            for (const auto &item : page.items)
                *out.add_items() = messageOf(item);
            return out;
        }

        Answer<proto::Item> findItem(const proto::ItemRequest &request)
        {
            const auto [status, object] = tryGetSingleObject(request.object_id());
            if (!status.ok())
                return status;
            const auto target = items::find(
                object, QString::fromStdString(request.path()), convertIntoVariant(request.column()));
            if (!target)
                return statusOf(target.problem, target.message);
            return messageOf(items::describe(object, target));
        }

        /* ---------------------------------- Places -------------------------------- */

        // Specter's frame and tooltip lie on top of what they show.
        QWidget *widgetAt(const QPoint &point)
        {
            auto *found = QApplication::widgetAt(point);
            if (!found || !isOwn(found->window()))
                return found;

            QWidgetList windows{
                QApplication::activePopupWidget(), QApplication::activeModalWidget(), QApplication::activeWindow()};
            windows += QApplication::topLevelWidgets();
            for (auto *window : std::as_const(windows))
            {
                if (!window || !window->isVisible() || isOwn(window) ||
                    !window->geometry().contains(point))
                    continue;
                auto *child = window->childAt(window->mapFromGlobal(point));
                return child ? child : window;
            }
            return nullptr;
        }

        Answer<proto::ObjectId> objectAt(const proto::Offset &request)
        {
            auto *widget = widgetAt(QPoint(request.x(), request.y()));
            return widget ? specter::messageOf(widget) : proto::ObjectId{};
        }

        // Where an action can be seen: its entry in a menu or a menu bar, its button in a tool bar.
        std::optional<QRect> placeOf(QAction *action)
        {
            for (auto *object : action->associatedObjects())
            {
                auto *widget = qobject_cast<QWidget *>(object);
                if (!widget || !widget->isVisible() || !action->isVisible())
                    continue;
                QRect rect;
                if (const auto *menu = qobject_cast<QMenu *>(widget))
                    rect = menu->actionGeometry(action);
                else if (const auto *bar = qobject_cast<QMenuBar *>(widget))
                    rect = bar->actionGeometry(action);
                else if (const auto *tools = qobject_cast<QToolBar *>(widget))
                {
                    if (const auto *button = tools->widgetForAction(action); button && button->isVisible())
                        rect = button->geometry();
                }
                if (!rect.isEmpty())
                    return QRect(widget->mapToGlobal(rect.topLeft()), rect.size());
            }
            return std::nullopt;
        }

        Answer<proto::Bounds> getBounds(const proto::ObjectId &request)
        {
            const auto [status, object] = tryGetSingleObject(request);
            if (!status.ok())
                return status;

            proto::Bounds bounds;
            if (auto *action = qobject_cast<QAction *>(object))
            {
                const auto place = placeOf(action);
                write(place.value_or(QRect()), bounds.mutable_rect());
                bounds.set_visible(place.has_value());
                return bounds;
            }
            const auto [no_widget, widget] = tryGetSingleWidget(request);
            if (!no_widget.ok())
                return no_widget;
            write(QRect(widget->mapToGlobal(QPoint(0, 0)), widget->size()), bounds.mutable_rect());
            bounds.set_visible(widget->isVisible());
            return bounds;
        }

        /* ---------------------------------- Streams ------------------------------- */

        struct TreeChangeOf
        {
            proto::TreeChange operator()(const TreeObservedAction::ObjectAdded &action) const
            {
                proto::TreeChange change;
                *change.mutable_added()->mutable_object_id() = specter::messageOf(action.object_id);
                *change.mutable_added()->mutable_parent_id() = specter::messageOf(action.parent_id);
                return change;
            }

            proto::TreeChange operator()(const TreeObservedAction::ObjectRemoved &action) const
            {
                proto::TreeChange change;
                *change.mutable_removed()->mutable_object_id() = specter::messageOf(action.object_id);
                return change;
            }

            proto::TreeChange operator()(const TreeObservedAction::ObjectRenamed &action) const
            {
                proto::TreeChange change;
                *change.mutable_renamed()->mutable_object_id() = specter::messageOf(action.object_id);
                change.mutable_renamed()->mutable_object_query()->set_query(
                    action.object_query.toString().toStdString());
                return change;
            }

            proto::TreeChange operator()(const TreeObservedAction::ObjectReparented &action) const
            {
                proto::TreeChange change;
                *change.mutable_reparented()->mutable_object_id() = specter::messageOf(action.object_id);
                *change.mutable_reparented()->mutable_parent_id() = specter::messageOf(action.parent_id);
                return change;
            }
        };

        class TreeChanges final : public StreamSource
        {
        public:
            explicit TreeChanges(Stream<proto::TreeChange> stream) : m_observer(searcher())
            {
                QObject::connect(
                    &m_observer, &TreeObserver::actionReported,
                    [this, stream](const TreeObservedAction &action)
                    {
                        stream.write(action.visit(TreeChangeOf{}));
                        // A client that does not keep up finds out later what has become of the objects in the meantime.
                        if (stream.waiting() >= kMostWaiting)
                        {
                            m_observer.pause();
                            stream.tellWhenWaiting(kMostWaiting / 4);
                        }
                    });
                m_observer.start();
            }

            void resume() override { m_observer.resume(); }

        private:
            static constexpr int kMostWaiting = 4000;

            TreeObserver m_observer;
        };

        struct PropertyChangeOf
        {
            proto::PropertyChange operator()(const PropertyObservedAction::PropertyAdded &action) const
            {
                proto::PropertyChange change;
                auto *added = change.mutable_added();
                added->set_property_name(action.property.toStdString());
                *added->mutable_value() = convertIntoValue(action.value);
                added->set_read_only(action.read_only);
                return change;
            }

            proto::PropertyChange operator()(const PropertyObservedAction::PropertyRemoved &action) const
            {
                proto::PropertyChange change;
                change.mutable_removed()->set_property_name(action.property.toStdString());
                return change;
            }

            proto::PropertyChange operator()(const PropertyObservedAction::PropertyUpdated &action) const
            {
                proto::PropertyChange change;
                auto *updated = change.mutable_updated();
                updated->set_property_name(action.property.toStdString());
                *updated->mutable_old_value() = convertIntoValue(action.old_value);
                *updated->mutable_new_value() = convertIntoValue(action.new_value);
                return change;
            }
        };

        class PropertyChanges final : public StreamSource
        {
        public:
            PropertyChanges(QObject *object, Stream<proto::PropertyChange> stream) : m_observer(object)
            {
                QObject::connect(
                    &m_observer, &PropertyObserver::actionReported,
                    [this, stream](const PropertyObservedAction &action)
                    {
                        stream.write(action.visit(PropertyChangeOf{}));
                        // Each message may have a whole document in it, so they must not pile up.
                        if (stream.waiting() >= kMostWaiting)
                        {
                            m_observer.pause();
                            stream.tellWhenWaiting(kMostWaiting / 4);
                        }
                    });
                m_observer.start();
            }

            void resume() override { m_observer.resume(); }

        private:
            static constexpr int kMostWaiting = 40;

            PropertyObserver m_observer;
        };
    } // namespace

    /* ------------------------------- ObjectService ---------------------------- */

    void ObjectService::start(Calls &calls)
    {
        calls.read("ObjectService.GetTree", this, &Async::RequestGetTree, getTree);
        calls.read("ObjectService.Find", this, &Async::RequestFind, find);
        calls.read("ObjectService.GetObjectQuery", this, &Async::RequestGetObjectQuery, getObjectQuery);
        calls.read("ObjectService.GetParent", this, &Async::RequestGetParent, getParent);
        calls.read("ObjectService.GetChildren", this, &Async::RequestGetChildren, getChildren);

        // A method that is still running answers with `finished` unset.
        calls.change("ObjectService.CallMethod", this, &Async::RequestCallMethod, callMethod);
        calls.change("ObjectService.UpdateProperty", this, &Async::RequestUpdateProperty, updateProperty);

        calls.read("ObjectService.GetMethods", this, &Async::RequestGetMethods, getMethods);
        calls.read("ObjectService.GetProperties", this, &Async::RequestGetProperties, getProperties);
        calls.read("ObjectService.GetProperty", this, &Async::RequestGetProperty, getProperty);

        calls.read("ObjectService.GetItems", this, &Async::RequestGetItems, getItems);
        calls.read("ObjectService.FindItem", this, &Async::RequestFindItem, findItem);

        calls.read("ObjectService.ObjectAt", this, &Async::RequestObjectAt, objectAt);
        calls.read("ObjectService.GetBounds", this, &Async::RequestGetBounds, getBounds);

        calls.stream(
            "ObjectService.ListenTreeChanges", this, &Async::RequestListenTreeChanges,
            [](const Empty &, Stream<proto::TreeChange> stream) -> std::unique_ptr<StreamSource>
            { return std::make_unique<TreeChanges>(std::move(stream)); });
        calls.stream(
            "ObjectService.ListenPropertiesChanges", this, &Async::RequestListenPropertiesChanges,
            [](const proto::ObjectId &id, Stream<proto::PropertyChange> stream)
                -> std::unique_ptr<StreamSource>
            {
                const auto [status, object] = tryGetSingleObject(id);
                if (!status.ok())
                {
                    stream.end(status);
                    return nullptr;
                }
                return std::make_unique<PropertyChanges>(object, std::move(stream));
            });
    }

} // namespace specter
