#ifndef SPECTER_SEARCH_ITEMS_H
#define SPECTER_SEARCH_ITEMS_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QList>
#include <QModelIndex>
#include <QObject>
#include <QRect>
#include <QString>
#include <QStringList>
#include <QVariant>
/* --------------------------------- Standard ------------------------------- */
#include <optional>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

class QAction;

// The entries of the widgets that have some, and how to find one by what the user reads.
//
// Objects with items: every QAbstractItemView but a header (also its viewport), QComboBox, QTabBar (also QTabWidget),
// QMenu and QMenuBar.
//
// Two ways lead to an item:
// - `parent`, `row`, `column`: numbers, as the recorder has always written them. `parent` is "row:column/row:column" from
//   the top of the model, see record/item_path.h. Without one the rows are meant that the widget shows at the top, in a
//   view that shows a part of its model those of that part.
// - `path`, `column`: texts. "Fruit/Apple" is the row Apple below the row Fruit; a slash inside a text is written "\/".
//   A backslash is an ordinary character, only directly before a slash two of them stand for one: "C:\\/Users" is the row
//   Users below the row "C:\". The path names a ROW, by the texts of the first column that is not hidden. `column` picks
//   the cell in that row: a number, or the text of the column's header; without it the first column that is not hidden.
//   When no row has that name and a column is given, the cell with that text in that column is meant.
//
// Texts are compared as the user sees them (the delegate's text: "1,000"), or as the model gives them ("1000"). In menus
// and tab bars the "&" of a shortcut letter and what follows a tab are no part of the text.
// What the user cannot see does not count: hidden rows, invisible tabs and actions, separators.
//
// Some models load their rows bit by bit, while the user scrolls. They are asked for as many as a question needs.
//
// Everything here belongs to the GUI thread.
namespace specter::items
{

    /* ----------------------------------- Texts -------------------------------- */

    /// "Fruit", "Red/Green" -> "Fruit/Red\/Green".
    [[nodiscard]] LIB_SPECTER_API QString joinPath(const QStringList &texts);
    [[nodiscard]] LIB_SPECTER_API QStringList splitPath(const QString &path);

    /// "&Open…\tCtrl+O" -> "Open…", as a menu, a tab or a button shows it.
    [[nodiscard]] LIB_SPECTER_API QString withoutMnemonic(const QString &text);

    /* ------------------------------------ Find -------------------------------- */

    enum class Problem
    {
        None,
        NoItems,      // the object is none of those that have items
        NoSuchItem,
        Ambiguous,    // several items have these texts
        NoSuchColumn
    };

    /// Where an item is, in all the forms that somebody needs who wants to act on it.
    struct LIB_SPECTER_API Target
    {
        Problem problem = Problem::None;
        QString message; // why there is none, in words for the user

        int row = -1; // in a tab bar the tab, in a combo box the entry, in a menu the action
        int column = 0;
        QString parent;
        QModelIndex index;        // item views and combo boxes
        QList<QAction *> actions; // menus: from the outermost entry to the one that is meant

        explicit operator bool() const { return problem == Problem::None; }
    };

    [[nodiscard]] LIB_SPECTER_API bool hasItems(const QObject *object);

    /// The one item with these texts. Of a model that loads its rows bit by bit no more are loaded than it takes to find one,
    /// so a second one with the same texts far below is not noticed.
    [[nodiscard]] LIB_SPECTER_API Target
    find(QObject *object, const QString &path, const QVariant &column = {});

    /// The item at these numbers.
    [[nodiscard]] LIB_SPECTER_API Target
    at(QObject *object, const QString &parent, int row, int column = 0);

    /* ----------------------------------- Record ------------------------------- */

    /// The path of texts that `find` leads back to this very row with; nullopt when there is none: another row has the
    /// same texts, the text is empty, or the rows are too many to look at all of them while somebody clicks.
    [[nodiscard]] LIB_SPECTER_API std::optional<QString>
    uniquePath(QObject *object, const QModelIndex &index);
    /// The same for a combo box, a tab bar, and a menu without its submenus.
    [[nodiscard]] LIB_SPECTER_API std::optional<QString> uniquePath(QObject *object, int row);

    /// What to write for `column`: the header's text when it says more than the number and only this column has it, else
    /// the number.
    [[nodiscard]] LIB_SPECTER_API QVariant columnName(QObject *object, int column);

    /* ------------------------------------ Look -------------------------------- */

    enum class Check
    {
        None, // there is nothing to check
        Unchecked,
        Partially,
        Checked
    };

    struct LIB_SPECTER_API Item
    {
        int row = 0;
        int column = 0;
        QString parent;
        QString text;
        QString path; // of its row
        QVariant value; // the data behind the text when it is a number, a date, a time or a truth value
        Check check = Check::None;
        bool selected = false;
        bool current = false;
        bool enabled = false;
        bool expanded = false;
        int children = 0; // as far as the model has loaded them
        std::optional<QRect> bounds; // the part of it that can be seen, inside the object
    };

    struct LIB_SPECTER_API Page
    {
        Problem problem = Problem::None;
        QString message;

        int rowCount = 0; // of the parent, also the hidden ones, as far as the model has loaded them
        bool more = false; // there are more rows than that, or too many below them to give them all
        int columnCount = 0;
        QStringList columns; // the texts of the header, one for every column
        QList<Item> items;   // row by row
    };

    /// How many rows one page has at most.
    inline constexpr int kRowsAtOnce = 1000;

    /// `target` has to be one that was found in `object`.
    [[nodiscard]] LIB_SPECTER_API Item describe(QObject *object, const Target &target);

    /// The items below `parent`, from `firstRow` on. `rows`: how many, 0 for kRowsAtOnce. `below`: also all the items
    /// below those, parents first; the page then ends after the first row with which it has kRowsAtOnce of them.
    [[nodiscard]] LIB_SPECTER_API Page list(
        QObject *object, const QString &parent = {}, int firstRow = 0, int rows = 0,
        bool below = false);

} // namespace specter::items

#endif // SPECTER_SEARCH_ITEMS_H
