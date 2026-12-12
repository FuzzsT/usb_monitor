// Expose only floppy interfaces and DOS links to \Device\FloppyN.
// No write access, pass-through commands, lock or dismount operations.
#define _WIN32_WINNT 0x0A00
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <initguid.h>
#include <winioctl.h>
#include <setupapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
#include <fcntl.h>
#include <io.h>
#pragma comment(lib,"setupapi.lib")

static int fail(const char *step,DWORD err) {
    fprintf(stderr,"%s %lu\n",step,err);
    return 1;
}
static void printName(const WCHAR *name) {
    char buf[16384];
    if(WideCharToMultiByte(CP_UTF8,0,name,-1,buf,sizeof buf,NULL,NULL)) puts(buf);
}
static int allowed(const WCHAR* requested) {
    int found=0;
    HDEVINFO set=SetupDiGetClassDevsW(&GUID_DEVINTERFACE_FLOPPY,NULL,NULL,DIGCF_DEVICEINTERFACE|DIGCF_PRESENT);
    if(set!=INVALID_HANDLE_VALUE) {
        SP_DEVICE_INTERFACE_DATA iface={sizeof(iface)};
        for(DWORD i=0;SetupDiEnumDeviceInterfaces(set,NULL,&GUID_DEVINTERFACE_FLOPPY,i,&iface);i++) {
            DWORD size=0;
            SetupDiGetDeviceInterfaceDetailW(set,&iface,NULL,0,&size,NULL,NULL);
            if(!size) continue;
            PSP_DEVICE_INTERFACE_DETAIL_DATA_W info=calloc(1,size);
            if(!info) break;
            info->cbSize=sizeof(*info);
            if(SetupDiGetDeviceInterfaceDetailW(set,&iface,info,size,NULL,NULL)) {
                if(!requested) printName(info->DevicePath);
                else if(!_wcsicmp(requested,info->DevicePath)) found=1;
            }
            free(info);
        }
        SetupDiDestroyDeviceInfoList(set);
    }
    WCHAR path[]=L"\\\\.\\A:", dest[1024];
    for(WCHAR ch=L'A';ch<=L'Z';ch++) {
        path[4]=ch;
        if(!QueryDosDeviceW(path+4,dest,ARRAYSIZE(dest))) continue;
        const WCHAR prefix[]=L"\\Device\\Floppy";
        size_t len=wcslen(prefix);
        if(!_wcsnicmp(dest,prefix,len) && dest[len] &&
           wcsspn(dest+len,L"0123456789")==wcslen(dest+len)) {
            if(!requested) printName(path);
            else if(!_wcsicmp(requested,path)) found=1;
        }
    }
    return found;
}

static int readMedia(HANDLE disk, const WCHAR *op, unsigned long lba) {
    DISK_GEOMETRY g={0};
    DWORD returned=0;
    if(!DeviceIoControl(disk,IOCTL_DISK_GET_DRIVE_GEOMETRY,NULL,0,&g,sizeof(g),&returned,NULL))
        return fail("geometry",GetLastError());
    if(returned<sizeof(g) || g.Cylinders.QuadPart<1 || g.Cylinders.QuadPart>65536 ||
       g.TracksPerCylinder<1 || g.TracksPerCylinder>256 ||
       g.SectorsPerTrack<1 || g.SectorsPerTrack>256 ||
       g.BytesPerSector<128 || g.BytesPerSector>4096 ||
       (g.BytesPerSector&(g.BytesPerSector-1))) return fail("geometry",ERROR_INVALID_DATA);
    ULONGLONG total=g.Cylinders.QuadPart*g.TracksPerCylinder*g.SectorsPerTrack;
    if(total*g.BytesPerSector>64ull*1024*1024) return fail("limit",ERROR_NOT_SUPPORTED);
    DWORD header[]={ (DWORD)g.Cylinders.QuadPart,g.TracksPerCylinder,g.SectorsPerTrack,
                     g.BytesPerSector,(DWORD)g.MediaType };
    if(fwrite(header,sizeof(header),1,stdout)!=1) return 1;
    if(!wcscmp(op,L"info")) return 0;
    if(lba>=total) return fail("range",ERROR_SECTOR_NOT_FOUND);
    DWORD count=!wcscmp(op,L"image")?(DWORD)total:1;
    LARGE_INTEGER offset;
    offset.QuadPart=(LONGLONG)lba*g.BytesPerSector;
    if(!SetFilePointerEx(disk,offset,NULL,FILE_BEGIN)) return fail("seek",GetLastError());
    BYTE* sector=VirtualAlloc(NULL,g.BytesPerSector,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);
    if(!sector) return fail("memory",GetLastError());
    int rc=0;
    for(DWORD i=0;i<count;i++) {
        DWORD n=0;
        BOOL ok=ReadFile(disk,sector,g.BytesPerSector,&n,NULL);
        if(!ok || n!=g.BytesPerSector) {
            DWORD err=ok?ERROR_READ_FAULT:GetLastError();
            fprintf(stderr,"LBA=%lu ",lba+i);
            rc=fail("read",err);
            break;
        }
        if(fwrite(sector,1,n,stdout)!=n) {rc=1;break;}
    }
    VirtualFree(sector,0,MEM_RELEASE);
    return rc;
}
int wmain(int argc,WCHAR **argv) {
    SetErrorMode(SEM_FAILCRITICALERRORS);
    if(argc==2 && !wcscmp(argv[1],L"list")) {allowed(NULL);return 0;}
    if(argc!=4 || (wcscmp(argv[1],L"info") && wcscmp(argv[1],L"image") && wcscmp(argv[1],L"sector"))) return 2;
    if(!allowed(argv[2])) return fail("device",ERROR_DEVICE_NOT_CONNECTED);
    if(!argv[3][0] || wcsspn(argv[3],L"0123456789")!=wcslen(argv[3])) return 2;
    unsigned long lba=wcstoul(argv[3],NULL,10);
    if(wcscmp(argv[1],L"sector") && lba) return 2;
    _setmode(_fileno(stdout),_O_BINARY);
    DWORD access=!wcscmp(argv[1],L"info")?0:GENERIC_READ;
    HANDLE h=CreateFileW(argv[2],access,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL);
    if(h==INVALID_HANDLE_VALUE) return fail("open",GetLastError());
    int rc=readMedia(h,argv[1],lba);
    CloseHandle(h);
    return rc;
}
