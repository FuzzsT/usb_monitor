#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <swdevice.h>
#include <shobjidl.h>
#include <shlobj.h>
#include <wrl/client.h>
#include <cstdio>
#include <cwchar>
#pragma comment(lib,"swdevice.lib")
#pragma comment(lib,"ole32.lib")
#pragma comment(lib,"shell32.lib")
#pragma comment(lib,"uuid.lib")
using Microsoft::WRL::ComPtr;

static void check(HRESULT hr) { if (FAILED(hr)) throw hr; }
static HANDLE ready;
static HRESULT created = E_PENDING;
static void CALLBACK completed(HSWDEVICE, HRESULT hr, PVOID, PCWSTR) {
    created = hr;
    SetEvent(ready);
}

// Description only. No driver matching IDs or class GUIDs are copied.
static void node(const wchar_t* id, const wchar_t* title) {
    if (wcslen(id)!=32 || wcsspn(id,L"0123456789abcdef")!=32 ||
        !*title || wcslen(title)>200) throw E_INVALIDARG;
    SW_DEVICE_CREATE_INFO info{};
    info.cbSize = sizeof(info);
    info.pszInstanceId = id;
    info.pszzHardwareIds = L"USBMonitor\\OfflineProfile\0";
    info.pszDeviceDescription = title;
    info.CapabilityFlags = SWDeviceCapabilitiesRemovable;
    HSWDEVICE handle = nullptr;
    ready = CreateEventW(nullptr,TRUE,FALSE,nullptr);
    if (!ready) throw E_FAIL;
    check(SwDeviceCreate(L"USBMonitor", L"HTREE\\ROOT\\0", &info, 0, nullptr,
                         completed,nullptr,&handle));
    if (WaitForSingleObject(ready,15000)!=WAIT_OBJECT_0) {
        SwDeviceClose(handle);
        throw HRESULT_FROM_WIN32(ERROR_TIMEOUT);
    }
    if (SUCCEEDED(created)) {
        puts("READY");
        fflush(stdout);
        getchar(); // EOF on parent exit also releases the software node.
    }
    SwDeviceClose(handle);
    CloseHandle(ready);
    check(created);
}

static void importFiles(const wchar_t* destination) {
    ComPtr<IShellItem> dir, computer;
    check(SHCreateItemFromParsingName(destination,nullptr,IID_PPV_ARGS(dir.GetAddressOf())));
    check(SHGetKnownFolderItem(FOLDERID_ComputerFolder,KF_FLAG_DEFAULT,nullptr,
                              IID_PPV_ARGS(computer.GetAddressOf())));
    ComPtr<IFileOpenDialog> dialog;
    check(CoCreateInstance(CLSID_FileOpenDialog,nullptr,CLSCTX_INPROC_SERVER,
                           IID_PPV_ARGS(dialog.GetAddressOf())));
    check(dialog->SetOptions(FOS_ALLOWMULTISELECT | FOS_ALLNONSTORAGEITEMS |
                             FOS_NOCHANGEDIR | FOS_DONTADDTORECENT | FOS_PATHMUSTEXIST));
    check(dialog->SetFolder(computer.Get()));
    dialog->SetTitle(L"USB Monitor - wybierz pliki z telefonu (MTP)");
    dialog->SetOkButtonLabel(L"Kopiuj do biblioteki");
    check(dialog->Show(nullptr));
    ComPtr<IShellItemArray> items;
    check(dialog->GetResults(items.GetAddressOf()));
    ComPtr<IFileOperation> op;
    check(CoCreateInstance(CLSID_FileOperation,nullptr,CLSCTX_INPROC_SERVER,
                           IID_PPV_ARGS(op.GetAddressOf())));
    check(op->SetOperationFlags(FOF_RENAMEONCOLLISION | FOFX_EARLYFAIL | FOF_NOERRORUI));
    const auto hr = op->CopyItems(items.Get(),dir.Get());
    check(hr);
    check(op->PerformOperations());
    BOOL cancelled=TRUE;
    check(op->GetAnyOperationsAborted(&cancelled));
    if(cancelled) throw HRESULT_FROM_WIN32(ERROR_CANCELLED);
}
int wmain(int argc, wchar_t** argv) {
    try {
        check(CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED));
        if (argc==4 && !wcscmp(argv[1],L"node")) node(argv[2],argv[3]);
        else if (argc==3 && !wcscmp(argv[1],L"import")) importFiles(argv[2]);
        else if (argc!=2 || wcscmp(argv[1],L"--test")) return 2;
        CoUninitialize();
        return 0;
    } catch (HRESULT hr) {
        fprintf(stderr,"HRESULT 0x%08lX\n",(unsigned long)hr);
        return 1;
    }
}
