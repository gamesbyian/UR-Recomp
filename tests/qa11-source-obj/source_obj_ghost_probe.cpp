#include "source_obj_ghost_raster.hpp"
#include <fstream>
#include <iostream>
#include <string>
using namespace ur::presentation;

int main(int argc, char** argv) {
    // Independent synthetic checks for all planes, palette-index zero,
    // clipping, row padding, invalid input and all four orientations.
    SourceObjTiles tiles{};
    tiles[0][0] = 0x80;
    tiles[0][1] = 0x40;
    tiles[0][16] = 0x20;
    tiles[0][17] = 0x10;
    const auto pixels = decode_source_obj(tiles,false,false);
    if (pixels[0]!=1 || pixels[1]!=2 || pixels[2]!=4 || pixels[3]!=8 ||
        pixels[4]!=0 || decode_source_obj(tiles,true,false)[63]!=1 ||
        decode_source_obj(tiles,false,true)[4032]!=1 ||
        decode_source_obj(tiles,true,true)[4095]!=1) return 1;
    SourceObjPalette palette{};
    palette[0]=0xffffffff; palette[1]=0xffff0000;
    palette[2]=0xff00ff00; palette[4]=0xff0000ff; palette[8]=0xffffffff;
    std::array<std::uint32_t,12> surface{};
    surface.fill(0xff000000);
    if (!blend_source_obj_ghost(surface.data(),surface.size(),6,4,2,
                                -1,0,1,pixels,palette,128)) return 2;
    if (surface[0]!=0xff008000 || surface[1]!=0xff000080 ||
        surface[2]!=0xff808080 || surface[3]!=0xff000000 ||
        surface[4]!=0xff000000 || surface[5]!=0xff000000 ||
        surface[6]!=0xff000000) return 3;
    const auto before=surface;
    auto invalid=pixels; invalid.back()=16;
    if (blend_source_obj_ghost(surface.data(),surface.size(),6,4,2,
                               0,0,1,invalid,palette) || surface!=before ||
        blend_source_obj_ghost(surface.data(),11,6,4,2,0,0,1,pixels,palette) ||
        surface!=before) return 4;
    if (argc==1) return 0;
    if (argc!=5) return 5;
    std::ifstream in(argv[1],std::ios::binary);
    for (auto& cell:tiles)
        if (!in.read(reinterpret_cast<char*>(cell.data()),cell.size())) return 6;
    if (in.peek()!=std::char_traits<char>::eof()) return 7;
    const auto out=decode_source_obj(tiles,std::string(argv[2])=="1",std::string(argv[3])=="1");
    std::ofstream f(argv[4],std::ios::binary|std::ios::trunc);
    if (!f.write(reinterpret_cast<const char*>(out.data()),out.size())) return 8;
    f.close();
    return f ? 0 : 9;
}
