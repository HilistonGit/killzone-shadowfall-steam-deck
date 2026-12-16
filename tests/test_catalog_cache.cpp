#include "../gpu/shadps4/common/catalog_cache.h"
#include <cassert>
#include <string>

int main() {
    using Common::FS::CatalogCachePath;
    const std::filesystem::path root{"player/cache"};
    const std::string a(64, 'a'), b(64, 'b');
    assert(CatalogCachePath(root, a.c_str()) == root / "catalogs" / a);
    assert(CatalogCachePath(root, a.c_str()) != CatalogCachePath(root, b.c_str()));
    assert(CatalogCachePath(root, nullptr) == root);
    assert(CatalogCachePath(root, "bad") == root);
    assert(CatalogCachePath(root, ("../" + a.substr(3)).c_str()) == root);
}
