package demo.web;

import demo.service.ItemValidationService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/items")
public class ItemAdminController {

    private final ItemValidationService itemValidationService;

    public ItemAdminController(ItemValidationService itemValidationService) {
        this.itemValidationService = itemValidationService;
    }

    @PostMapping
    public Map<String, Object> createItem() {
        return itemValidationService.validateAndCreate();
    }
}
