// Qwen3.5 2B: fixed 16 heads, width 128. The state input belongs to the prompt cache.
#include "onnxruntime_c_api.h"
extern "C" int _fltused = 0;

struct Batch {
    const float *in[6];
    float *state, *out;
    size_t n;
};

static void head(void* data, size_t h) {
    auto& b = *static_cast<Batch*>(data);
    float* s = b.state + h*128*128;
    for (size_t t=0; t<b.n; ++t) {
        size_t i = t*16+h;
        const float* q = b.in[1]+i*128;
        const float* k = b.in[2]+i*128;
        const float* v = b.in[3]+i*128;
        const float* old = t ? s : b.in[0]+h*128*128;
        float beta = b.in[4][i], decay = b.in[5][i];
        float tmp[128], result[128];
        for (int c=0;c<128;++c) tmp[c]=result[c]=0;
        for (int r=0;r<128;r+=4) {
            for (int c=0;c<128;++c) {
                float sum=0;
                for (int j=r;j<r+4;++j) {
                    float p = old[128*j+c]*decay;
                    s[128*j+c] = p;
                    sum += k[j]*p;
                }
                tmp[c] += sum;
            }
        }
        for (int c=0;c<128;++c) tmp[c]=(v[c]-tmp[c])*beta;
        for (int r=0;r<128;r+=4) {
            for (int c=0;c<128;++c) {
                float sum=0;
                for (int j=r;j<r+4;++j) {
                    float z = s[128*j+c]+k[j]*tmp[c];
                    s[128*j+c]=z;
                    sum += q[j]*z;
                }
                result[c] += sum;
            }
        }
        for (int c=0;c<128;++c) b.out[i*128+c]=result[c];
    }
}

#define TRY(expr) do { if (auto* error=(expr)) return error; } while(0)
static OrtStatus* compute(void* kernel, OrtKernelContext* ctx) {
    auto* api=static_cast<const OrtApi*>(kernel);
    Batch b;
    for (int i=0;i<6;++i) {
        const OrtValue* x;
        TRY(api->KernelContext_GetInput(ctx,i,&x));
        OrtTensorTypeAndShapeInfo* info;
        TRY(api->GetTensorTypeAndShape(x,&info));
        size_t count;
        auto* error=api->GetTensorShapeElementCount(info,&count);
        api->ReleaseTensorTypeAndShapeInfo(info);
        if (error) return error;
        if (i==1) b.n=count/2048;
        if (count==0 || count!=(i==0 ? 16*128*128 : b.n*(i<4 ? 2048 : 16)))
            return api->CreateStatus(ORT_INVALID_ARGUMENT,"Unexpected Qwen delta tensor size");
        void* ptr;
        TRY(api->GetTensorMutableData(const_cast<OrtValue*>(x),&ptr));
        b.in[i]=static_cast<float*>(ptr);
    }
    int64_t dims[][4]={{16,128,128},{(int64_t)b.n,16,1,128}};
    for (int i=0;i<2;++i) {
        OrtValue* y;
        TRY(api->KernelContext_GetOutput(ctx,i,dims[i],3+i,&y));
        void* ptr;
        TRY(api->GetTensorMutableData(y,&ptr));
        (i ? b.out : b.state)=static_cast<float*>(ptr);
    }
    return api->KernelContext_ParallelFor(ctx,head,16,0,&b);
}

static OrtCustomOp op = {
    .version=ORT_API_VERSION,
    .GetName=[](const OrtCustomOp*){return "QwenDelta";},
    .GetExecutionProviderType=[](const OrtCustomOp*)->const char*{return nullptr;},
    .GetInputType=[](const OrtCustomOp*,size_t){return ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT;},
    .GetInputTypeCount=[](const OrtCustomOp*){return size_t(6);},
    .GetOutputType=[](const OrtCustomOp*,size_t){return ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT;},
    .GetOutputTypeCount=[](const OrtCustomOp*){return size_t(2);},
    .KernelDestroy=[](void*){},
    .GetInputCharacteristic=[](const OrtCustomOp*,size_t){return INPUT_OUTPUT_REQUIRED;},
    .GetOutputCharacteristic=[](const OrtCustomOp*,size_t){return INPUT_OUTPUT_REQUIRED;},
    .GetInputMemoryType=[](const OrtCustomOp*,size_t){return OrtMemTypeDefault;},
    .CreateKernelV2=[](const OrtCustomOp*,const OrtApi* api,const OrtKernelInfo*,void** out)->OrtStatus*{
        *out=const_cast<OrtApi*>(api); return nullptr;
    },
    .KernelComputeV2=compute
};

extern "C" __declspec(dllexport) OrtStatus* RegisterCustomOps(OrtSessionOptions* opts,const OrtApiBase* base) {
    auto* api=base->GetApi(ORT_API_VERSION);
    OrtCustomOpDomain* domain;
    TRY(api->CreateCustomOpDomain("kana",&domain));
    TRY(api->CustomOpDomain_Add(domain,&op));
    return api->AddCustomOpDomain(opts,domain);
}

