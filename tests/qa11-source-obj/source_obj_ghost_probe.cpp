#include "source_obj_ghost_raster.hpp"
#include "source_obj_ghost_provider.hpp"
#include <vector>
#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
using namespace ur::presentation;

// Test-only pinned source file. Product code never opens a ROM.
bool read_fixture(const void* opaque, std::uint8_t bank, std::uint16_t addr,
                  std::uint8_t* dst, std::size_t count) noexcept {
    const auto& rom=*static_cast<const std::vector<std::uint8_t>*>(opaque);
    if (addr<0x8000u || count>0x10000u-static_cast<unsigned>(addr)) return false;
    const std::size_t off=(static_cast<unsigned>(bank)&0x7fu)*0x8000u+
                          (static_cast<unsigned>(addr)&0x7fffu);
    if (off>rom.size() || count>rom.size()-off) return false;
    std::copy_n(rom.data()+off,count,dst);
    return true;
}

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
    // Exercise the actual native composition helper on both geometries:
    // copy the complete prepared field, translate by 43 without scaling,
    // preserve every other pixel and leave padded destination rows alone.
    for (const int width : {256,342}) {
        const int pitch = width + 7;
        const int offset = width == 342 ? 43 : 0;
        std::vector<std::uint32_t> field(width*224);
        for (std::size_t i=0;i<field.size();++i)
            field[i]=0xff000000u | (static_cast<std::uint32_t>(i)&0x00ffffffu);
        std::vector<std::uint32_t> dest(pitch*224,0xdeadbeefu);
        auto expected=dest;
        for (int y=0;y<224;++y)
            std::copy_n(field.data()+y*width,width,expected.data()+y*pitch);
        if (!blend_source_obj_ghost(expected.data(),expected.size(),pitch,
                                    width,224,offset+12,37,1,pixels,palette)) return 19;
        if (!compose_centered_source_obj_ghost(
                reinterpret_cast<std::uint8_t*>(dest.data()),pitch*4,
                reinterpret_cast<const std::uint8_t*>(field.data()),width,224,
                12,37,pixels,palette) || dest!=expected) return 20;
        if (compose_centered_source_obj_ghost(
                reinterpret_cast<std::uint8_t*>(dest.data()),(width-1)*4,
                reinterpret_cast<const std::uint8_t*>(field.data()),width,224,
                12,37,pixels,palette) || dest!=expected) return 21;
        if (compose_centered_source_obj_ghost(
                reinterpret_cast<std::uint8_t*>(dest.data()),pitch*4,
                reinterpret_cast<const std::uint8_t*>(field.data()),304,224,
                12,37,pixels,palette) || dest!=expected) return 22;
    }
    // Actual product projection: preserve stock admission and only extend
    // ordinary unscaled fully margin-contained rejected grids.
    const auto project=[](int x,int y,int width,unsigned shift=0,unsigned mask=255,
                          bool alt=false,unsigned lower=0xffc0,unsigned upper=256) {
        return project_source_obj_ghost(static_cast<std::uint16_t>(x),
            static_cast<std::uint16_t>(y),shift,lower,upper,mask,alt,width);
    };
    using XY=std::pair<int,int>;
    if (project(259,112,342)!=XY{259,112} || project(-70,20,342)!=XY{-70,20} ||
        project(256,20,342)!=XY{256,20} || project(298,20,342)!=XY{298,20} ||
        project(-106,20,342)!=XY{-106,20} ||
        project(259,112,256) || project(-70,20,256) ||
        project(299,20,342) || project(-107,20,342) ||
        project(259,-42,342) || project(259,225,342) ||
        project(259,112,342,0,127) || project(259,112,342,0,255,true) ||
        project(259,112,342,1) || project(-50,20,342,0,255,false,0xffd8) ||
        project(250,20,342,0,255,false,0xffc0,240)) return 23;
    for (int width : {256,342}) {
        if (project(12,37,width)!=XY{12,37} ||
            project(-1,-1,width)!=XY{-1,-1} ||
            project(255,20,width)!=XY{255,20} ||
            project(12,37,width,0,15)!=XY{12,37} ||
            project(12,37,width,1)!=XY{12,37}) return 24;
    }
    // Restrict shipping admission to the independently observed combinations.
    for (std::uint16_t s=0;s<5;++s) for (std::uint16_t g=0;g<5;++g) {
        const bool expected=(s==0 && g==0) || (g==1 && (s==0 || s==2));
        if (source_obj_ghost_pose_supported(s,g)!=expected) return 17;
    }
    if (source_obj_ghost_pose_supported(65535,1) ||
        source_obj_ghost_pose_supported(0,65535)) return 18;
    if (resolve_source_obj_tiles(nullptr,nullptr,{0,0,0,false})) return 10;
    const std::vector<std::uint8_t> empty;
    if (resolve_source_obj_tiles(read_fixture,&empty,{0,0,0,false})) return 11;
    if (argc==1) return 0;
    if (argc==10 && std::string(argv[1])=="--resolve") {
        std::ifstream f(argv[2],std::ios::binary|std::ios::ate);
        const auto size=f.tellg();
        if (size<=0 || size>8*1024*1024) return 12;
        std::vector<std::uint8_t> rom(static_cast<std::size_t>(size));
        f.seekg(0);
        if (!f.read(reinterpret_cast<char*>(rom.data()),
                    static_cast<std::streamsize>(rom.size()))) return 13;
        const auto u16=[](const char* s) {
            return static_cast<std::uint16_t>(std::strtoul(s,nullptr,10));
        };
        const auto resolved=resolve_source_obj_tiles(read_fixture,&rom,
            {u16(argv[3]),u16(argv[4]),u16(argv[5]),u16(argv[6])!=0});
        if (!resolved || resolve_source_obj_tiles(read_fixture,&rom,
                                                  {65535,0,0,false})) return 14;
        const auto raster=decode_source_obj(*resolved,u16(argv[7])!=0,u16(argv[8])!=0);
        std::ofstream out(argv[9],std::ios::binary|std::ios::trunc);
        if (!out.write(reinterpret_cast<const char*>(raster.data()),raster.size())) return 15;
        out.close();
        return out ? 0 : 16;
    }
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
