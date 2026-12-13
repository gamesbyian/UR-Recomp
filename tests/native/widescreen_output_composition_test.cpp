#include "widescreen_output_composition.hpp"

#include <array>
#include <cassert>

using namespace ur::product;

int main() {
    assert(resolve_output_geometry_representation(false) ==
           HostGraphicsRepresentation::Original);
    assert(resolve_output_geometry_representation(true) ==
           HostGraphicsRepresentation::Remastered);

    const HostRational authentic_par{7, 6};
    const HostRational square_par{1, 1};
    const HostRational target_16x9{16, 9};
    const HostRational wide_fit{512, 513};
    const HostRational identity_fit{1, 1};

    const auto original_wide = resolve_16x9_output_composition(
        HostGraphicsRepresentation::Original,
        HostSceneComposition::WorldExpand);
    assert(original_wide.logical_view_width == 342);
    assert(original_wide.logical_view_height == 224);
    assert(original_wide.display_pixel_aspect == authentic_par);
    assert(original_wide.target_output_aspect == target_16x9);
    assert(original_wide.horizontal_fit == wide_fit);
    assert(!original_wide.center_logical_view);
    assert(original_wide.expose_added_world);

    const auto original_fixed = resolve_16x9_output_composition(
        HostGraphicsRepresentation::Original,
        HostSceneComposition::FixedCenter);
    assert(original_fixed.logical_view_width == 256);
    assert(original_fixed.logical_view_height == 224);
    assert(original_fixed.display_pixel_aspect == authentic_par);
    assert(original_fixed.target_output_aspect == target_16x9);
    assert(original_fixed.horizontal_fit == identity_fit);
    assert(original_fixed.center_logical_view);
    assert(!original_fixed.expose_added_world);

    const auto remastered_wide = resolve_16x9_output_composition(
        HostGraphicsRepresentation::Remastered,
        HostSceneComposition::WorldExpand);
    assert(remastered_wide.logical_view_width == 342);
    assert(remastered_wide.logical_view_height == 224);
    assert(remastered_wide.display_pixel_aspect == square_par);
    assert(remastered_wide.target_output_aspect == target_16x9);
    assert(remastered_wide.horizontal_fit == identity_fit);
    assert(!remastered_wide.center_logical_view);
    assert(remastered_wide.expose_added_world);

    const auto remastered_fixed = resolve_16x9_output_composition(
        HostGraphicsRepresentation::Remastered,
        HostSceneComposition::FixedCenter);
    assert(remastered_fixed.logical_view_width == 256);
    assert(remastered_fixed.logical_view_height == 224);
    assert(remastered_fixed.display_pixel_aspect == square_par);
    assert(remastered_fixed.target_output_aspect == target_16x9);
    assert(remastered_fixed.horizontal_fit == identity_fit);
    assert(remastered_fixed.center_logical_view);
    assert(!remastered_fixed.expose_added_world);

    const HostOutputViewport wide_1080{0, 0, 1920, 1080};
    const HostOutputViewport fixed_1080{240, 0, 1440, 1080};
    const HostOutputViewport wide_1280x1024{0, 152, 1280, 720};
    const HostOutputViewport fixed_1280x1024{160, 152, 960, 720};
    const HostOutputViewport empty_viewport{};

    assert(resolve_output_viewport(original_wide, 1920, 1080) == wide_1080);
    assert(resolve_output_viewport(original_fixed, 1920, 1080) == fixed_1080);

    // QA-10: actual UHD drawable geometry. 342x224 source with 7:6 PAR
    // and 512:513 fit fills 16:9 without cropping the final eight lines.
    // Original 256x224 keeps its authentic 4:3 visible content centered;
    // neither layout silently promotes a 216-high legacy crop.
    const HostOutputViewport wide_4k{0, 0, 3840, 2160};
    const HostOutputViewport fixed_4k{480, 0, 2880, 2160};
    assert(resolve_output_viewport(original_wide, 3840, 2160) == wide_4k);
    assert(resolve_output_viewport(original_fixed, 3840, 2160) == fixed_4k);
    // QA-10: a *square-pixel* 342x224 Remastered scene does not have the
    // Original-mode 7:6 display PAR. Retaining 342 logical columns cannot
    // populate a physical 16:9 UHD drawable with square source texels.
    // Explicitly preserve true output geometry, without quietly stretching
    // the source/authoring grid to pass a future HD-asset acceptance gate.
    const HostOutputViewport remastered_wide_4k{271, 0, 3298, 2160};
    const HostOutputViewport remastered_fixed_4k{685, 0, 2469, 2160};
    assert(resolve_output_viewport(remastered_wide, 3840, 2160) ==
           remastered_wide_4k);
    assert(resolve_output_viewport(remastered_fixed, 3840, 2160) ==
           remastered_fixed_4k);
    assert(remastered_wide_4k.width < wide_4k.width);
    assert(remastered_wide_4k.x > 0);
    assert(remastered_wide.display_pixel_aspect == square_par);
    assert(original_wide.display_pixel_aspect == authentic_par);
    // The wide Remastered source remains narrower than the 16:9 drawable
    // until independently authored square-pixel border/world content exists.
    const HostOutputViewport remastered_wide_1080{135, 0, 1649, 1080};
    assert(resolve_output_viewport(remastered_wide, 1920, 1080) ==
           remastered_wide_1080);

    const HostOutputViewport portrait_4k_drawable{0, 1312, 2160, 1215};
    assert(resolve_output_viewport(original_wide, 2160, 3840) ==
           portrait_4k_drawable);

    assert(resolve_output_viewport(original_wide, 1280, 1024) == wide_1280x1024);
    assert(resolve_output_viewport(original_fixed, 1280, 1024) == fixed_1280x1024);
    assert(resolve_output_viewport(original_fixed, 0, 1080) == empty_viewport);

    HostWidescreenSceneState scene{};
    assert(observe_widescreen_scene(&scene, 0x00, 0xD7) ==
           HostSceneComposition::FixedCenter);
    assert(observe_widescreen_scene(&scene, 0x01, 0x00) ==
           HostSceneComposition::FixedCenter);

    assert(observe_widescreen_scene(&scene, 0x00, 0x3C) ==
           HostSceneComposition::FixedCenter);
    assert(observe_widescreen_scene(&scene, 0x01, 0x00) ==
           HostSceneComposition::WorldExpand);
    // Incidental in-race scratch must not replace the latched 1P identity.
    assert(observe_widescreen_scene(&scene, 0x01, 0x3E) ==
           HostSceneComposition::WorldExpand);
    // Results/pre-race remain centered even while the mode latch persists.
    assert(observe_widescreen_scene(&scene, 0x00, 0x99) ==
           HostSceneComposition::FixedCenter);
    assert(observe_widescreen_scene(&scene, 0x01, 0x00) ==
           HostSceneComposition::WorldExpand);

    assert(observe_widescreen_scene(&scene, 0x00, 0x3D) ==
           HostSceneComposition::FixedCenter);
    assert(observe_widescreen_scene(&scene, 0x01, 0x00) ==
           HostSceneComposition::WorldExpand);

    assert(observe_widescreen_scene(&scene, 0x00, 0x3E) ==
           HostSceneComposition::FixedCenter);
    assert(observe_widescreen_scene(&scene, 0x01, 0x00) ==
           HostSceneComposition::WorldExpand);
    // VS results remain centered.
    assert(observe_widescreen_scene(&scene, 0x00, 0xF9) ==
           HostSceneComposition::FixedCenter);

    reset_widescreen_scene_state(&scene);
    assert(observe_widescreen_scene(&scene, 0x01, 0x00) ==
           HostSceneComposition::FixedCenter);
    assert(observe_widescreen_scene(nullptr, 0x01, 0x00) ==
           HostSceneComposition::FixedCenter);

    // QA03: stock 2P selection followed by course-load scratch 3C at
    // NMI 8610 (before active == 1) must retain the 2P mode. Real
    // frontend 1P/VS selections and real D7 exit must still be recognized.
    const auto observe_guest = [&](std::uint8_t active, std::uint8_t menu,
                                   std::uint8_t low, std::uint8_t high) {
        return observe_widescreen_scene(
            &scene, active, qualified_stock_frontend_menu(menu, low, high));
    };
    assert(observe_guest(0x3C, 0x3D, 0x0C, 0xF6) ==
           HostSceneComposition::FixedCenter);
    assert(scene.race_mode == HostRacePresentationMode::TwoPlayer);
    for (const auto scratch : {0x3C, 0x3E, 0xD7}) {
        assert(observe_guest(0x00, scratch, 0x10, 0x86) ==
               HostSceneComposition::FixedCenter);
        assert(scene.race_mode == HostRacePresentationMode::TwoPlayer);
        assert(qualified_stock_frontend_menu(scratch, 0x10, 0x86) == 0);
    }
    assert(observe_guest(0x01, 0x00, 0x10, 0x86) ==
           HostSceneComposition::WorldExpand);
    assert(scene.race_mode == HostRacePresentationMode::TwoPlayer);
    assert(qualified_stock_frontend_menu(0xD7, 0x0C, 0xF6) == 0xD7);
    assert(observe_guest(0x00, 0x3C, 0x0C, 0xF6) ==
           HostSceneComposition::FixedCenter);
    assert(scene.race_mode == HostRacePresentationMode::OnePlayer);
    assert(observe_guest(0x00, 0x3E, 0x0C, 0xF6) ==
           HostSceneComposition::FixedCenter);
    assert(scene.race_mode == HostRacePresentationMode::Vs);
    reset_widescreen_scene_state(&scene);
    assert(observe_guest(0x00, 0x3D, 0x10, 0x86) ==
           HostSceneComposition::FixedCenter);
    assert(scene.race_mode == HostRacePresentationMode::Unknown);

    // QA10 property sweep: real C++ viewport arithmetic including tiny,
    // odd, portrait and UHD drawables; keep source dimensions invariant.
    const HostOutputCompositionPlan plans[] = {
        original_wide, original_fixed, remastered_wide, remastered_fixed,
    };
    const auto check_drawable = [&](int drawable_w, int drawable_h) {
        for (const auto& plan : plans) {
            const auto vp = resolve_output_viewport(plan, drawable_w, drawable_h);
            assert(vp.width >= 1 && vp.height >= 1);
            assert(vp.x >= 0 && vp.y >= 0);
            assert(vp.x + vp.width <= drawable_w);
            assert(vp.y + vp.height <= drawable_h);
            assert(plan.logical_view_height == 224);
            assert(plan.logical_view_width == 256 || plan.logical_view_width == 342);
        }
    };
    for (int w = 1; w <= 256; ++w) {
        for (int h = 1; h <= 256; ++h) {
            check_drawable(w, h);
        }
    }
    for (const auto& size : std::array<std::array<int, 2>, 9>{{
             {{257, 255}}, {{511, 513}}, {{1280, 1024}},
             {{1920, 1080}}, {{2560, 1440}}, {{3440, 1440}},
             {{3840, 2160}}, {{2160, 3840}}, {{7680, 4320}},
         }}) {
        check_drawable(size[0], size[1]);
    }
    for (const auto& plan : plans) {
        assert(resolve_output_viewport(plan, 0, 2160) == empty_viewport);
        assert(resolve_output_viewport(plan, 3840, 0) == empty_viewport);
        assert(resolve_output_viewport(plan, -1, 2160) == empty_viewport);
    }

    return 0;
}
