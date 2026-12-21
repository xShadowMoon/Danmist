/*
 * 雾幕 Danmist Windows 原生启动器（2026-11-29）
 *
 * 在本进程内直接加载自带的 python\python3XX.dll 并执行 desktop.py，不额外预载 .NET 运行时，
 * 因而任务管理器、系统音量合成器、Windows 防火墙、OBS「应用程序音频捕获」均直接识别为 Danmist.exe（雾幕），
 * 而不再显示 pythonw.exe。
 */
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>
#include <stdlib.h>

typedef int (*PyMainFn)(int argc, wchar_t **argv);

static void show_err(const wchar_t *msg) {
    MessageBoxW(NULL, msg, L"雾幕 Danmist", MB_OK | MB_ICONERROR);
}

static int find_python_dll(const wchar_t *py_dir, wchar_t *out, size_t out_len) {
    wchar_t pattern[MAX_PATH];
    WIN32_FIND_DATAW fd;
    HANDLE h;
    int found = 0;

    if (swprintf(pattern, MAX_PATH, L"%ls\\python3*.dll", py_dir) <= 0) {
        return 0;
    }
    h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) {
        return 0;
    }
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            continue;
        }
        /* 优先选择带次版本号的 python3XX.dll（例如 python313.dll），避开稳定 ABI 桩 python3.dll */
        if (_wcsicmp(fd.cFileName, L"python3.dll") == 0) {
            continue;
        }
        if (swprintf(out, out_len, L"%ls\\%ls", py_dir, fd.cFileName) > 0) {
            found = 1;
            break;
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    return found;
}

int WINAPI wWinMain(HINSTANCE hInstance, HINSTANCE hPrevInstance, PWSTR lpCmdLine, int nCmdShow) {
    (void)hInstance;
    (void)hPrevInstance;
    (void)lpCmdLine;
    (void)nCmdShow;

    wchar_t exe_path[MAX_PATH];
    wchar_t app_dir[MAX_PATH];
    wchar_t py_dir[MAX_PATH];
    wchar_t dll_path[MAX_PATH];
    wchar_t script_path[MAX_PATH];
    wchar_t *slash;

    DWORD n = GetModuleFileNameW(NULL, exe_path, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) {
        show_err(L"无法获取雾幕程序路径。");
        return 1;
    }
    wcscpy(app_dir, exe_path);
    slash = wcsrchr(app_dir, L'\\');
    if (!slash) {
        show_err(L"雾幕程序路径无效。");
        return 1;
    }
    *slash = L'\0';
    SetCurrentDirectoryW(app_dir);

    if (swprintf(py_dir, MAX_PATH, L"%ls\\python", app_dir) <= 0 ||
        swprintf(script_path, MAX_PATH, L"%ls\\desktop.py", app_dir) <= 0) {
        show_err(L"雾幕安装路径过长，请移到较短的文件夹（例如 D:\\Danmist）。");
        return 1;
    }
    if (GetFileAttributesW(script_path) == INVALID_FILE_ATTRIBUTES) {
        show_err(L"找不到 desktop.py，请完整解压或重新安装雾幕。");
        return 1;
    }
    if (!find_python_dll(py_dir, dll_path, MAX_PATH)) {
        show_err(L"找不到自带的 python 运行库（python\\python3*.dll），请完整解压或重新安装雾幕。");
        return 1;
    }

    SetDllDirectoryW(py_dir);
    HMODULE py_mod = LoadLibraryW(dll_path);
    if (!py_mod) {
        wchar_t err_buf[256];
        swprintf(err_buf, 256, L"加载自带 Python 失败（错误码 %lu），请完整解压到不含特殊字符的目录，或检查是否被杀毒软件拦截。", (unsigned long)GetLastError());
        show_err(err_buf);
        return 1;
    }
    PyMainFn py_main = (PyMainFn)GetProcAddress(py_mod, "Py_Main");
    if (!py_main) {
        show_err(L"Python 运行库缺少 Py_Main 入口。");
        FreeLibrary(py_mod);
        return 1;
    }

    int argc = 0;
    wchar_t **orig_argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    int extra = (orig_argv && argc > 1) ? (argc - 1) : 0;
    wchar_t **new_argv = (wchar_t **)calloc((size_t)(extra + 3), sizeof(wchar_t *));
    if (!new_argv) {
        if (orig_argv) LocalFree(orig_argv);
        FreeLibrary(py_mod);
        return 1;
    }
    new_argv[0] = exe_path;
    new_argv[1] = script_path;
    for (int i = 0; i < extra; i++) {
        new_argv[i + 2] = orig_argv[i + 1];
    }

    int rc = py_main(extra + 2, new_argv);
    free(new_argv);
    if (orig_argv) {
        LocalFree(orig_argv);
    }
    return rc;
}
