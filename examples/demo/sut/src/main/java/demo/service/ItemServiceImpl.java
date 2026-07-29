package demo.service;

import demo.mapper.ItemMapper;

import java.util.List;
import java.util.Map;

public class ItemServiceImpl implements ItemService {

    private final ItemMapper itemMapper;
    private final AuditService auditService;

    public ItemServiceImpl(ItemMapper itemMapper, AuditService auditService) {
        this.itemMapper = itemMapper;
        this.auditService = auditService;
    }

    @Override
    public List<Map<String, Object>> findAll() {
        auditService.recordAccess("findAll");
        return itemMapper.selectAll();
    }
}
