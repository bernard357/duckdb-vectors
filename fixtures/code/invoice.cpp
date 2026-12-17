#include <utility>
#include <vector>

class Invoice {
public:
    explicit Invoice(std::vector<int> amounts) : amounts_(std::move(amounts)) {}

    int total() const {
        int sum = 0;
        for (int amount : amounts_) {
            sum += amount;
        }
        return sum;
    }

private:
    std::vector<int> amounts_;
};
