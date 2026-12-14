#include "renderdoc_replay.h"
#include <cstdio>

extern "C" void renderdoc__replay__marker() {}

static int verify(ICaptureFile *file, const char *path, const char *png)
{
  ResultDetails result = file->OpenFile(path, "rdc", nullptr);
  if(result.code != ResultCode::Succeeded)
    return 1;
  IReplayController *controller = nullptr;
  rdctie(result, controller) = file->OpenCapture(ReplayOptions(), nullptr);
  if(result.code != ResultCode::Succeeded)
  {
    std::fprintf(stderr, "%u\n", unsigned(result.code));
    return 2;
  }
  const auto &actions = controller->GetRootActions();
  const ActionDescription *last = actions.empty() ? nullptr : &actions.back();
  while(last && !last->children.empty())
    last = &last->children.back();
  int status = 3;
  if(last && (last->flags & ActionFlags::Present) && last->copyDestination != ResourceId())
  {
    controller->SetFrameEvent(last->eventId, true);
    TextureSave image;
    image.resourceId = last->copyDestination;
    image.destType = FileType::PNG;
    result = controller->SaveTexture(image, png);
    if(result.code == ResultCode::Succeeded)
      result = controller->GetFatalErrorStatus();
    std::printf("Present event %u: %u\n", last->eventId, unsigned(result.code));
    status = result.code == ResultCode::Succeeded ? 0 : 4;
  }
  controller->Shutdown();
  return status;
}

int main(int argc, char **argv)
{
  if(argc != 3) return 5;
  RENDERDOC_InitialiseReplay(GlobalEnvironment(), {});
  ICaptureFile *file = RENDERDOC_OpenCaptureFile();
  int status = verify(file, argv[1], argv[2]);
  file->Shutdown();
  RENDERDOC_ShutdownReplay();
  return status;
}