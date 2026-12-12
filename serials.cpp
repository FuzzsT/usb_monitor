// Read iSerialNumber on the physical hub port and map via driver key.
// Never infer a serial from the PnP instance suffix.
#include <windows.h>
#include <setupapi.h>
#include <initguid.h>
#include <usbiodef.h>
#include <usbioctl.h>
#include <cstdio>
#include <string>
#include <vector>
#pragma comment(lib,"setupapi.lib")

static std::string utf(const std::wstring& text) {
    auto n = WideCharToMultiByte(CP_UTF8,0,text.data(),(int)text.size(),nullptr,0,nullptr,nullptr);
    std::string out(n,0);
    WideCharToMultiByte(CP_UTF8,0,text.data(),(int)text.size(),out.data(),n,nullptr,nullptr);
    return out;
}
static void inspect(HANDLE hub, ULONG port) {
    DWORD got=0;
    alignas(8) BYTE buf[8192]={};
    auto conn = reinterpret_cast<PUSB_NODE_CONNECTION_INFORMATION_EX>(buf);
    conn->ConnectionIndex=port;
    if (!DeviceIoControl(hub,IOCTL_USB_GET_NODE_CONNECTION_INFORMATION_EX,
        buf,sizeof(buf),buf,sizeof(buf),&got,nullptr) || conn->ConnectionStatus!=DeviceConnected) return;
    auto device=conn->DeviceDescriptor;
    if (!device.iSerialNumber) return;
    ZeroMemory(buf,sizeof(buf));
    auto key=reinterpret_cast<PUSB_NODE_CONNECTION_DRIVERKEY_NAME>(buf);
    key->ConnectionIndex=port;
    if (!DeviceIoControl(hub,IOCTL_USB_GET_NODE_CONNECTION_DRIVERKEY_NAME,
        buf,sizeof(buf),buf,sizeof(buf),&got,nullptr) || key->ActualLength>=sizeof(buf)) return;
    std::wstring name(key->DriverKeyName);
    if (name.empty()) return;
    ZeroMemory(buf,sizeof(buf));
    auto req=reinterpret_cast<PUSB_DESCRIPTOR_REQUEST>(buf);
    req->ConnectionIndex=port;
    req->SetupPacket.bmRequest=0x80;
    req->SetupPacket.bRequest=USB_REQUEST_GET_DESCRIPTOR;
    req->SetupPacket.wValue=(USB_STRING_DESCRIPTOR_TYPE<<8)|device.iSerialNumber;
    req->SetupPacket.wIndex=0x409;
    req->SetupPacket.wLength=255;
    DWORD size=sizeof(USB_DESCRIPTOR_REQUEST)+255;
    if (!DeviceIoControl(hub,IOCTL_USB_GET_DESCRIPTOR_FROM_NODE_CONNECTION,
        buf,size,buf,size,&got,nullptr) || got<sizeof(USB_DESCRIPTOR_REQUEST)+4) return;
    auto s=reinterpret_cast<PUSB_STRING_DESCRIPTOR>(req->Data);
    if (s->bDescriptorType!=USB_STRING_DESCRIPTOR_TYPE || s->bLength<4 ||
        s->bLength%2 || got<sizeof(USB_DESCRIPTOR_REQUEST)+s->bLength) return;
    std::wstring serial(s->bString,(s->bLength-2)/2);
    for (auto c:serial) if(c<32) return;
    printf("%s\tVID_%04X&PID_%04X\t%s\n",utf(name).c_str(),device.idVendor,device.idProduct,utf(serial).c_str());
}
int main() {
    HDEVINFO set=SetupDiGetClassDevsW(&GUID_DEVINTERFACE_USB_HUB,nullptr,nullptr,DIGCF_PRESENT|DIGCF_DEVICEINTERFACE);
    if(set==INVALID_HANDLE_VALUE) return 1;
    SP_DEVICE_INTERFACE_DATA iface={sizeof(iface)};
    for(DWORD i=0;SetupDiEnumDeviceInterfaces(set,nullptr,&GUID_DEVINTERFACE_USB_HUB,i,&iface);i++) {
        DWORD bytes=0;
        SetupDiGetDeviceInterfaceDetailW(set,&iface,nullptr,0,&bytes,nullptr);
        if (!bytes) continue;
        std::vector<BYTE> storage(bytes);
        auto detail=reinterpret_cast<PSP_DEVICE_INTERFACE_DETAIL_DATA_W>(storage.data());
        detail->cbSize=sizeof(*detail);
        if(!SetupDiGetDeviceInterfaceDetailW(set,&iface,detail,bytes,nullptr,nullptr)) continue;
        HANDLE hub=CreateFileW(detail->DevicePath,GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,
            nullptr,OPEN_EXISTING,0,nullptr);
        if(hub==INVALID_HANDLE_VALUE) continue;
        USB_NODE_INFORMATION node={};
        DWORD got=0;
        if(DeviceIoControl(hub,IOCTL_USB_GET_NODE_INFORMATION,&node,sizeof(node),&node,sizeof(node),&got,nullptr))
            for(ULONG p=1;p<=node.u.HubInformation.HubDescriptor.bNumberOfPorts;p++) inspect(hub,p);
        CloseHandle(hub);
    }
    SetupDiDestroyDeviceInfoList(set);
}
