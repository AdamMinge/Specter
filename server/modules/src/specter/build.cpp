/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QtGlobal>
/* -------------------------------------------------------------------------- */

// What this library was built with, as one line in its file. The client reads it there (specter/client/fits.py) before the
// library goes into an application, and says what does not fit: a library with the wrong Qt cannot say anything itself.

#define SPECTER_TEXT_OF(x) #x
#define SPECTER_TEXT(x) SPECTER_TEXT_OF(x)

#if defined(_MSC_VER)
#define SPECTER_COMPILER "MSVC " SPECTER_TEXT(_MSC_VER)
#elif defined(__clang__)
#define SPECTER_COMPILER "Clang " __clang_version__
#else
#define SPECTER_COMPILER "GCC " __VERSION__
#endif

// On Windows this is the runtime, which has to be the application's; elsewhere both go together.
#if defined(_DEBUG) || (!defined(_MSC_VER) && !defined(NDEBUG))
#define SPECTER_KIND "debug"
#else
#define SPECTER_KIND "release"
#endif

extern "C"
{
    LIB_SPECTER_API extern const char specter_build[];
    const char specter_build[] = "specter-build: version=" SPECTER_VERSION_STR " qt=" QT_VERSION_STR " kind=" SPECTER_KIND
                                 " compiler=" SPECTER_COMPILER;
}
