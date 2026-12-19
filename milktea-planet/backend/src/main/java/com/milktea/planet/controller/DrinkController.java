package com.milktea.planet.controller;

import com.milktea.planet.annotation.OperationLog;
import com.milktea.planet.common.Result;
import com.milktea.planet.dto.CreateDrinkRequest;
import com.milktea.planet.dto.DrinkVO;
import com.milktea.planet.dto.UpdateStockRequest;
import com.milktea.planet.service.DrinkService;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
@RequestMapping("/api/drinks")
public class DrinkController {

    private final DrinkService drinkService;

    public DrinkController(DrinkService drinkService) {
        this.drinkService = drinkService;
    }

    @GetMapping
    public Result<List<DrinkVO>> list(@RequestParam(required = false) String keyword,
                                      @RequestParam(required = false) String category) {
        return Result.success(drinkService.listOnSale(keyword, category));
    }

    @GetMapping("/{id}")
    public Result<DrinkVO> detail(@PathVariable Long id) {
        return Result.success(drinkService.getById(id));
    }

    @PostMapping
    @OperationLog(value = "新增饮品", logArgs = true)
    public Result<DrinkVO> create(@Valid @RequestBody CreateDrinkRequest request) {
        return Result.success(drinkService.createDrink(request));
    }

    @PatchMapping("/{id}/stock")
    @OperationLog(value = "修改饮品库存")
    public Result<DrinkVO> updateStock(@PathVariable Long id, @Valid @RequestBody UpdateStockRequest request) {
        return Result.success(drinkService.updateStock(id, request));
    }
}
