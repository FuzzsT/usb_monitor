// Windows Media Foundation capture. The parent owns the AVI and finalizes it
// independently of this process, even if a driver hangs on removal.
#define NOMINMAX
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <wrl/client.h>
#include <cstdio>
#include <string>
#include <vector>
#include <io.h>
#include <fcntl.h>
#include <cstdlib>
#pragma comment(lib,"mfplat.lib")
#pragma comment(lib,"mf.lib")
#pragma comment(lib,"mfreadwrite.lib")
#pragma comment(lib,"mfuuid.lib")
#pragma comment(lib,"ole32.lib")
using Microsoft::WRL::ComPtr;

void check(HRESULT hr) { if (FAILED(hr)) throw hr; }
std::string utf8(const wchar_t* s) {
    int len = WideCharToMultiByte(CP_UTF8,0,s,-1,nullptr,0,nullptr,nullptr);
    if (!len) throw E_FAIL;
    std::string result(len,0);
    WideCharToMultiByte(CP_UTF8,0,s,-1,result.data(),len,nullptr,nullptr);
    result.pop_back();
    return result;
}
std::wstring attr(IMFActivate* a, REFGUID key) {
    WCHAR* p = nullptr;
    UINT32 n = 0;
    check(a->GetAllocatedString(key,&p,&n));
    std::wstring result(p,n);
    CoTaskMemFree(p);
    return result;
}
void emit(UINT32 w, UINT32 h, BYTE* top, LONG stride) {
    UINT32 header[] = {w,h};
    if (fwrite(header,sizeof(header),1,stdout)!=1) throw E_ABORT;
    for (UINT32 i=0;i<h;i++)
        if (fwrite(top + static_cast<ptrdiff_t>(i)*stride,4,w,stdout)!=w) throw E_ABORT;
    if (fflush(stdout)) throw E_ABORT;
}
void capture(IMFActivate* device) {
    ComPtr<IMFMediaSource> source;
    check(device->ActivateObject(IID_PPV_ARGS(source.GetAddressOf())));
    ComPtr<IMFAttributes> options;
    check(MFCreateAttributes(&options,2));
    check(options->SetUINT32(MF_SOURCE_READER_ENABLE_VIDEO_PROCESSING,TRUE));
    check(options->SetUINT32(MF_READWRITE_DISABLE_CONVERTERS,FALSE));
    ComPtr<IMFSourceReader> reader;
    check(MFCreateSourceReaderFromMediaSource(source.Get(),options.Get(),&reader));
    const DWORD v = MF_SOURCE_READER_FIRST_VIDEO_STREAM;
    ComPtr<IMFMediaType> output;
    check(MFCreateMediaType(&output));
    check(output->SetGUID(MF_MT_MAJOR_TYPE,MFMediaType_Video));
    check(output->SetGUID(MF_MT_SUBTYPE,MFVideoFormat_RGB32));
    check(reader->SetCurrentMediaType(v,nullptr,output.Get()));
    ComPtr<IMFMediaType> actual;
    check(reader->GetCurrentMediaType(v,&actual));
    UINT32 w=0,h=0;
    check(MFGetAttributeSize(actual.Get(),MF_MT_FRAME_SIZE,&w,&h));
    if (!w || !h || w>8192 || h>8192) throw E_INVALIDARG;
    LONG stride = static_cast<LONG>(MFGetAttributeUINT32(actual.Get(),MF_MT_DEFAULT_STRIDE,w*4));
    for (;;) {
        DWORD flags=0;
        ComPtr<IMFSample> sample;
        check(reader->ReadSample(v,0,nullptr,&flags,nullptr,&sample));
        if (flags & (MF_SOURCE_READERF_ERROR | MF_SOURCE_READERF_ENDOFSTREAM |
                     MF_SOURCE_READERF_CURRENTMEDIATYPECHANGED)) break;
        if (!sample) continue;
        ComPtr<IMFMediaBuffer> buffer;
        check(sample->ConvertToContiguousBuffer(&buffer));
        ComPtr<IMF2DBuffer> surface;
        BYTE* p=nullptr;
        LONG pitch=0;
        if (SUCCEEDED(buffer.As(&surface)) && SUCCEEDED(surface->Lock2D(&p,&pitch))) {
            emit(w,h,p,pitch);
            surface->Unlock2D();
        } else {
            DWORD size=0;
            check(buffer->Lock(&p,nullptr,&size));
            auto step=std::abs(static_cast<long long>(stride));
            if (step < w*4 || step*(h-1)+w*4 > size) throw E_FAIL;
            emit(w,h,stride<0 ? p+step*(h-1) : p,stride);
            buffer->Unlock();
        }
    }
    source->Shutdown();
}
void run(const wchar_t* target) {
    ComPtr<IMFAttributes> options;
    check(MFCreateAttributes(&options,1));
    check(options->SetGUID(MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE,MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_GUID));
    IMFActivate** raw=nullptr;
    UINT32 count=0;
    check(MFEnumDeviceSources(options.Get(),&raw,&count));
    std::vector<ComPtr<IMFActivate>> devices(count);
    for (UINT32 i=0;i<count;i++) devices[i].Attach(raw[i]);
    CoTaskMemFree(raw);
    bool list = !wcscmp(target,L"--list");
    for (auto& d: devices) {
        auto id=attr(d.Get(),MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_SYMBOLIC_LINK);
        if (list) {
            auto name=attr(d.Get(),MF_DEVSOURCE_ATTRIBUTE_FRIENDLY_NAME);
            for (auto& c:name) if (c<32) c=L' ';
            printf("%s\t%s\n",utf8(name.c_str()).c_str(),utf8(id.c_str()).c_str());
        } else if (!_wcsicmp(id.c_str(),target)) {
            capture(d.Get());
            return;
        }
    }
    if (!list) throw HRESULT_FROM_WIN32(ERROR_DEVICE_NOT_CONNECTED);
}
int wmain(int argc, wchar_t** argv) {
    if (argc!=2) return 2;
    _setmode(_fileno(stdout),_O_BINARY);
    try {
        if (!wcscmp(argv[1],L"--test")) {
            std::vector<BYTE> pixels(320*240*4);
            for (int i=0;i<8;i++) {
                for (int j=0;j<320*240;j++) pixels[j*4+2]=BYTE(30*i);
                emit(320,240,pixels.data(),320*4);
                Sleep(70);
            }
            return 0;
        }
        check(CoInitializeEx(nullptr,COINIT_MULTITHREADED));
        check(MFStartup(MF_VERSION));
        run(argv[1]);
        MFShutdown();
        CoUninitialize();
        return 0;
    } catch (HRESULT hr) {
        fprintf(stderr,"Media Foundation HRESULT 0x%08lX\n",static_cast<unsigned long>(hr));
        return 1;
    }
}
