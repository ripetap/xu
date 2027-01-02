/* Installer-only Win32 startup. Runs before the Xu entry, without a shell. */
#include <shellapi.h>
#include <wchar.h>
#include <stdlib.h>

static BOOL xu_setup_is_elevated(void) {
    HANDLE token = NULL;
    TOKEN_ELEVATION elevation = {0};
    DWORD size = 0;
    BOOL elevated = OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token) &&
        GetTokenInformation(token, TokenElevation, &elevation, sizeof(elevation), &size) &&
        elevation.TokenIsElevated;
    if (token) CloseHandle(token);
    return elevated;
}

/* Encode one argument with the same quoting rules as CommandLineToArgvW. */
static BOOL xu_setup_quote(wchar_t *out, size_t *used, const wchar_t *arg) {
    size_t slashes = 0;
    if (*used + 2 >= 32767) return FALSE;
    out[(*used)++] = L'"';
    for (const wchar_t *p = arg; ; ++p) {
        if (*p == L'\\') { ++slashes; continue; }
        size_t count = (*p == L'"' || !*p) ? slashes * 2 : slashes;
        if (*used + count + 4 >= 32767) return FALSE;
        while (count--) out[(*used)++] = L'\\';
        slashes = 0;
        if (!*p) break;
        if (*p == L'"') out[(*used)++] = L'\\';
        out[(*used)++] = *p;
    }
    out[(*used)++] = L'"';
    out[(*used)++] = L' ';
    out[*used] = 0;
    return TRUE;
}

static BOOL xu_setup_prefix_needs_admin(const wchar_t *prefix) {
    if (!prefix || !*prefix) return FALSE;
    wchar_t expanded[1024];
    const wchar_t *target = prefix;
    DWORD en = ExpandEnvironmentStringsW(prefix, expanded, 1024);
    if (en > 0 && en < 1024) target = expanded;
    static const wchar_t *const vars[] = {
        L"ProgramFiles", L"ProgramW6432", L"ProgramFiles(x86)", L"ProgramData", L"SystemRoot"
    };
    static const wchar_t *const fallbacks[] = {
        L"C:\\Program Files", L"C:\\Program Files", L"C:\\Program Files (x86)",
        L"C:\\ProgramData", L"C:\\Windows"
    };
    wchar_t base[1024];
    for (size_t i = 0; i < sizeof(vars) / sizeof(vars[0]); ++i) {
        DWORD n = GetEnvironmentVariableW(vars[i], base, 1024);
        const wchar_t *cmp = NULL;
        if (n > 0 && n < 1024) {
            while (n > 3 && (base[n - 1] == L'\\' || base[n - 1] == L'/')) base[--n] = 0;
            cmp = base;
        } else {
            cmp = fallbacks[i];
            n = (DWORD)wcslen(cmp);
        }
        if (_wcsnicmp(target, cmp, n) == 0) {
            wchar_t next = target[n];
            if (next == 0 || next == L'\\' || next == L'/') return TRUE;
        }
    }
    return FALSE;
}

/* -1 continues into Xu. Other results are the launcher exit status. */
static int xu_setup_startup(void) {
    int count = 0;
    wchar_t **args = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!args) return 1;
    if (count > 1 && (!wcscmp(args[1], L"pack") || !wcscmp(args[1], L"init") ||
                      !wcscmp(args[1], L"inspect") || !wcscmp(args[1], L"help"))) {
        LocalFree(args);
        return -1;
    }
    BOOL all_users = FALSE, current_user_explicit = FALSE, launch_only = FALSE, help = FALSE;
    const wchar_t *custom_prefix = NULL;
    for (int i = 1; i < count; ++i) {
        /* Values are data, including a prefix literally named '--all-users'. */
        if ((!wcscmp(args[i], L"--prefix") || !wcscmp(args[i], L"-p")) && i + 1 < count) {
            custom_prefix = args[++i];
            continue;
        }
        if (!wcsncmp(args[i], L"--prefix=", 9)) { custom_prefix = args[i] + 9; continue; }
        if (!wcsncmp(args[i], L"-p=", 3)) { custom_prefix = args[i] + 3; continue; }
        if (!wcscmp(args[i], L"--version") && i + 1 < count) { ++i; continue; }
        if (!wcscmp(args[i], L"--all-users")) { all_users = TRUE; current_user_explicit = FALSE; }
        if (!wcscmp(args[i], L"--current-user")) { all_users = FALSE; current_user_explicit = TRUE; }
        if (!wcscmp(args[i], L"--elevate-ui")) launch_only = TRUE;
        if (!wcscmp(args[i], L"--help") || !wcscmp(args[i], L"-h") || !wcscmp(args[i], L"/?")) help = TRUE;
    }
    if (!all_users && !current_user_explicit && custom_prefix && xu_setup_prefix_needs_admin(custom_prefix)) {
        all_users = TRUE;
    }
    BOOL elevated = xu_setup_is_elevated();
    SetEnvironmentVariableW(L"XU_SETUP_ELEVATED", elevated ? L"1" : L"0");
    if (!all_users || elevated || help) { LocalFree(args); return -1; }
    wchar_t *exe = (wchar_t *)calloc(32768, sizeof(wchar_t));
    wchar_t *params = (wchar_t *)calloc(32768, sizeof(wchar_t));
    size_t used = 0;
    DWORD length = exe ? GetModuleFileNameW(NULL, exe, 32768) : 0;
    BOOL valid = params && length && length < 32768;
    for (int i = 1; valid && i < count; ++i) valid = xu_setup_quote(params, &used, args[i]);
    LocalFree(args);
    if (!valid) { free(exe); free(params); return 1; }
    SHELLEXECUTEINFOW launch = {0};
    launch.cbSize = sizeof(launch);
    launch.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI;
    launch.lpVerb = L"runas";
    launch.lpFile = exe;
    launch.lpParameters = params;
    launch.nShow = SW_SHOWNORMAL;
    BOOL started = ShellExecuteExW(&launch);
    DWORD code = started ? 0 : GetLastError();
    free(exe); free(params);
    if (started && !launch_only) {
        if (!launch.hProcess || WaitForSingleObject(launch.hProcess, INFINITE) != WAIT_OBJECT_0 ||
            !GetExitCodeProcess(launch.hProcess, &code)) code = 1;
    }
    if (launch.hProcess) CloseHandle(launch.hProcess);
    return (int)code;
}

static void xu_setup_notify_environment(void) {
    SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, (LPARAM)L"Environment",
                        SMTO_ABORTIFHUNG, 5000, NULL);
}
