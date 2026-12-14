#pragma once
#include "gow3_streaming_diag.h"
namespace VmaDiag {
inline VKAPI_ATTR VkResult VKAPI_CALL Allocate(VkDevice d,const VkMemoryAllocateInfo* i,const VkAllocationCallbacks* a,VkDeviceMemory* m) {
    StreamingDiag::Scope s{StreamingDiag::ImageVkAllocate,StreamingDiag::in_image_creation};
    const auto result=VULKAN_HPP_DEFAULT_DISPATCHER.vkAllocateMemory(d,i,a,m);
    if(s.active) {
        const auto us=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-s.start).count();
        if(us>2000) std::printf("Image memory allocate: bytes=%llu type=%u wall_us=%lld result=%d\n",(unsigned long long)i->allocationSize,i->memoryTypeIndex,(long long)us,int(result));
    }
    return result;
}
inline VKAPI_ATTR VkResult VKAPI_CALL Create(VkDevice d,const VkImageCreateInfo* i,const VkAllocationCallbacks* a,VkImage* image) {
    StreamingDiag::Scope s{StreamingDiag::ImageVkCreate,StreamingDiag::in_image_creation};
    return VULKAN_HPP_DEFAULT_DISPATCHER.vkCreateImage(d,i,a,image);
}
inline VKAPI_ATTR void VKAPI_CALL Requirements(VkDevice d,VkImage i,VkMemoryRequirements* r) {
    StreamingDiag::Scope s{StreamingDiag::ImageVkRequirements,StreamingDiag::in_image_creation};
    VULKAN_HPP_DEFAULT_DISPATCHER.vkGetImageMemoryRequirements(d,i,r);
}
inline VKAPI_ATTR void VKAPI_CALL Requirements2(VkDevice d,const VkImageMemoryRequirementsInfo2* i,VkMemoryRequirements2* r) {
    StreamingDiag::Scope s{StreamingDiag::ImageVkRequirements,StreamingDiag::in_image_creation};
    VULKAN_HPP_DEFAULT_DISPATCHER.vkGetImageMemoryRequirements2(d,i,r);
}
inline VKAPI_ATTR VkResult VKAPI_CALL Bind(VkDevice d,VkImage i,VkDeviceMemory m,VkDeviceSize o) {
    StreamingDiag::Scope s{StreamingDiag::ImageVkBind,StreamingDiag::in_image_creation};
    return VULKAN_HPP_DEFAULT_DISPATCHER.vkBindImageMemory(d,i,m,o);
}
inline VKAPI_ATTR VkResult VKAPI_CALL Bind2(VkDevice d,uint32_t n,const VkBindImageMemoryInfo* i) {
    StreamingDiag::Scope s{StreamingDiag::ImageVkBind,StreamingDiag::in_image_creation};
    return VULKAN_HPP_DEFAULT_DISPATCHER.vkBindImageMemory2(d,n,i);
}
}
