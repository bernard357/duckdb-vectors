module invoice
  implicit none
contains
  subroutine total(amounts, count, result)
    integer, intent(in) :: count
    integer, intent(in) :: amounts(count)
    integer, intent(out) :: result
    integer :: i
    result = 0
    do i = 1, count
      result = result + amounts(i)
    end do
  end subroutine total
end module invoice
