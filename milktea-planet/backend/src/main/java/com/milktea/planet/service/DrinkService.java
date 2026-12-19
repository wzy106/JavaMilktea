package com.milktea.planet.service;

import com.milktea.planet.dto.CreateDrinkRequest;
import com.milktea.planet.dto.DrinkVO;
import com.milktea.planet.dto.UpdateStockRequest;

import java.util.List;

public interface DrinkService {

    List<DrinkVO> listOnSale(String keyword, String category);

    DrinkVO getById(Long id);

    DrinkVO createDrink(CreateDrinkRequest request);

    DrinkVO updateStock(Long id, UpdateStockRequest request);
}
