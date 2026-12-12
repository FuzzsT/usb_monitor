// Read-only enumeration of all present Windows device nodes. UTF-8 TSV.
#define _WIN32_WINNT 0x0A00
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <setupapi.h>
#include <cfgmgr32.h>
#include <objbase.h>
#include <initguid.h>
#include <devpkey.h>
#include <stdio.h>
#include <wchar.h>
#pragma comment(lib,"setupapi.lib")
#pragma comment(lib,"cfgmgr32.lib")
#pragma comment(lib,"advapi32.lib")
#pragma comment(lib,"ole32.lib")

static void field(const WCHAR *text, int last) {
    char out[32768];
    int n = WideCharToMultiByte(CP_UTF8,0,text,-1,out,sizeof out,NULL,NULL);
    for (int i=0;i<n-1;i++) if ((unsigned char)out[i]<32) out[i]=' ';
    if(n>1) fwrite(out,1,n-1,stdout);
    putchar(last?'\n':'\t');
}

static void attr(HDEVINFO set, SP_DEVINFO_DATA *d, const DEVPROPKEY *key, WCHAR *out, DWORD count) {
    DEVPROPTYPE type=0;
    DWORD size=0;
    out[0]=0;
    if (!SetupDiGetDevicePropertyW(set,d,key,&type,(BYTE*)out,(count-1)*sizeof(WCHAR),&size,0)) {
        out[0]=0;
        return;
    }
    out[size/2]=0;
    if(type==DEVPROP_TYPE_STRING_LIST) {
        for(DWORD i=0;i+1<size/2;i++) if(!out[i] && out[i+1]) out[i]=';';
    } else if(type==DEVPROP_TYPE_GUID && size==sizeof(GUID)) {
        GUID id;
        memcpy(&id,out,sizeof id);
        StringFromGUID2(&id,out,count);
    } else if(type==DEVPROP_TYPE_FILETIME && size==sizeof(FILETIME)) {
        FILETIME when;
        SYSTEMTIME s;
        memcpy(&when,out,sizeof when);
        out[0]=0;
        if(FileTimeToSystemTime(&when,&s) && s.wYear>1601)
            swprintf_s(out,count,L"%04u-%02u-%02uT%02u:%02u:%02u.%03uZ",
                       s.wYear,s.wMonth,s.wDay,s.wHour,s.wMinute,s.wSecond,s.wMilliseconds);
    } else if(type!=DEVPROP_TYPE_STRING) out[0]=0;
}

static void emit(HDEVINFO set, SP_DEVINFO_DATA *d) {
    WCHAR id[MAX_DEVICE_ID_LEN], value[8192], cls[256];
    if(!SetupDiGetDeviceInstanceIdW(set,d,id,MAX_DEVICE_ID_LEN,NULL)) return;
    field(id,0);
#define GET(k) attr(set,d,&DEVPKEY_Device_##k,value,ARRAYSIZE(value))
#define PUT(k) GET(k); field(value,0)
    GET(FriendlyName);
    if(!value[0]) { GET(BusReportedDeviceDesc); }
    if(!value[0]) { GET(DeviceDesc); }
    field(value[0]?value:id,0);
    attr(set,d,&DEVPKEY_Device_Class,cls,ARRAYSIZE(cls));
    if(!cls[0] && !SetupDiClassNameFromGuidW(&d->ClassGuid,cls,ARRAYSIZE(cls),NULL)) cls[0]=0;
    field(cls,0);
    if(!SetupDiGetClassDescriptionW(&d->ClassGuid,value,ARRAYSIZE(value),NULL)) value[0]=0;
    field(value,0);
    StringFromGUID2(&d->ClassGuid,value,ARRAYSIZE(value));
    field(value,0);
    PUT(ContainerId);
    PUT(Parent);
    PUT(Driver);
    PUT(LocationPaths);
    PUT(Service);
    PUT(LastArrivalDate);
    PUT(DriverInfPath);
    PUT(DriverVersion);
    PUT(HardwareIds);
    PUT(CompatibleIds);
    PUT(Manufacturer);
    PUT(EnumeratorName);
    value[0]=0;
    if(!_wcsicmp(cls,L"Ports")) {
        HKEY h=SetupDiOpenDevRegKey(set,d,DICS_FLAG_GLOBAL,0,DIREG_DEV,KEY_QUERY_VALUE);
        if(h!=INVALID_HANDLE_VALUE) {
            DWORD bytes=sizeof(value);
            if(RegGetValueW(h,NULL,L"PortName",RRF_RT_REG_SZ,NULL,value,&bytes)!=ERROR_SUCCESS)
                value[0]=0;
            RegCloseKey(h);
        }
    }
    field(value,0);
    ULONG flags=0,problem=0;
    if(CM_Get_DevNode_Status(&flags,&problem,d->DevInst,0)!=CR_SUCCESS) field(L"?",1);
    else if(problem) {
        swprintf_s(value,ARRAYSIZE(value),L"CM %lu",problem);
        field(value,1);
    } else field(L"OK",1);
}
int main(void) {
    HDEVINFO set=SetupDiGetClassDevsW(NULL,NULL,NULL,DIGCF_ALLCLASSES|DIGCF_PRESENT);
    if(set==INVALID_HANDLE_VALUE) return 1;
    SP_DEVINFO_DATA d={sizeof(d)};
    for(DWORD i=0;SetupDiEnumDeviceInfo(set,i,&d);i++) emit(set,&d);
    DWORD result=GetLastError();
    SetupDiDestroyDeviceInfoList(set);
    return result==ERROR_NO_MORE_ITEMS ? 0 : 2;
}
