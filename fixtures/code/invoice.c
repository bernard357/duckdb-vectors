#include <stdio.h>

struct line {
    int quantity;
    int price;
};

int total(struct line *lines, int count) {
    int sum = 0;
    for (int i = 0; i < count; i++) {
        sum += lines[i].quantity * lines[i].price;
    }
    return sum;
}
